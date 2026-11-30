#!/usr/bin/env python3
"""skill 触发回归测试:用一组固定提示,看模型第一步是否调用了期望的 skill(会真实调用模型,有费用)。

题库(JSON):{"prompts": [{"id": "t1", "prompt": "用户会说的话(不要写 skill 名)", "expected": "skill 调用名 或 null"}, ...]}
  expected 为 null 表示「不该触发任何 skill」,用来测误触发。示例见 references/trigger-suite.example.json。
  建议放在 <配置目录>/skills-archive/trigger-suite.json,跑完不要为了结果改题。

用法:
  python3 trigger_test.py <题库.json> --out <结果.jsonl> [--runs 2] [--model <模型>] [--parallel 4]
        [--config NAME=<settings.json> ...] [--max 60] [--dry-run]
  --config 可给多个,做 A/B:例如 --config now=<空对象文件> --config before=<套回旧值的 settings 片段>;
           不给就只测当前配置(名字 current)。片段只经 --settings 临时生效,不改任何文件。
  --max     运行次数上限(默认 60),超过就拒绝开跑,防止误开大批量。
  --dry-run 只打印将要跑几次,不调用模型。
  结果按行追加到 --out;中断后重跑同一命令会跳过已完成的组合。最后打印每个配置的命中率、误触发数与未命中明细。

安全:所有运行都在 /tmp 下、加 disableAllHooks(避免每次运行都触发记忆写入、活动上报等外部副作用),
并禁用会产生外部副作用的工具与全部 MCP 工具(-p 可能继承 auto 权限模式)。因此绝对触发率可能与日常略有不同,
用于前后对比是公平的。
"""
import argparse, json, os, random, subprocess, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor

DISALLOWED = ('Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent,mcp__*,Artifact,ArtifactComments,ArtifactData,'
              'CronCreate,CronDelete,DesignSync,EnterWorktree,ExitWorktree,PublishPlugin,PushNotification,RemoteTrigger,'
              'ReportFindings,ScheduleWakeup,SendMessage,ShareOnboardingGuide,TaskStop,Workflow')
NONE = '(none)'


def load_cfg(spec):
    name, _, path = spec.partition('=')
    data = json.load(open(path, encoding='utf-8')) if path else {}
    if not isinstance(data, dict):
        raise SystemExit('%s 必须是 JSON 对象' % path)
    data['disableAllHooks'] = True
    return name, json.dumps(data, ensure_ascii=False)


def first_skill(raw_path):
    first_tool = skill = subtype = None
    for line in open(raw_path, encoding='utf-8', errors='ignore'):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if o.get('type') == 'assistant' and first_tool is None:
            for b in (o.get('message') or {}).get('content') or []:
                if isinstance(b, dict) and b.get('type') == 'tool_use':
                    first_tool = b.get('name')
                    if first_tool == 'Skill':
                        skill = (b.get('input') or {}).get('skill')
                    break
        elif o.get('type') == 'result':
            subtype = o.get('subtype')
    return first_tool, skill, subtype


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('suite')
    ap.add_argument('--out', required=True)
    ap.add_argument('--runs', type=int, default=2)
    ap.add_argument('--model')
    ap.add_argument('--parallel', type=int, default=4)
    ap.add_argument('--config', action='append', default=[])
    ap.add_argument('--max', type=int, default=60)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()

    prompts = json.load(open(a.suite, encoding='utf-8'))['prompts']
    cfgs = dict(load_cfg(s) for s in (a.config or ['current=']))
    done = set()
    if os.path.exists(a.out):
        for l in open(a.out, encoding='utf-8'):
            if l.strip():
                o = json.loads(l)
                done.add((o['id'], o['config'], o['run']))
    jobs = [(p, c, r) for p in prompts for c in cfgs for r in range(1, a.runs + 1)
            if (p['id'], c, r) not in done]
    print('待跑 %d 次(题 %d × 配置 %d × 每题 %d 次,已完成 %d 次)'
          % (len(jobs), len(prompts), len(cfgs), a.runs, len(done)))
    if len(jobs) > a.max:
        raise SystemExit('超过 --max %d,先缩小题库或调高 --max' % a.max)
    if a.dry_run:
        return
    random.Random(0).shuffle(jobs)
    lock = threading.Lock()
    tmpdir = tempfile.mkdtemp(prefix='trigger-')

    def run(job):
        p, c, r = job
        fd, raw = tempfile.mkstemp(dir=tmpdir, suffix='.jsonl')
        os.close(fd)
        cmd = ['claude', '-p', p['prompt'], '--output-format', 'stream-json', '--verbose', '--max-turns', '2',
               '--settings', cfgs[c], '--disallowedTools', DISALLOWED]
        if a.model:
            cmd += ['--model', a.model]
        t0 = time.time()
        try:
            with open(raw, 'w') as f:
                rc = subprocess.run(cmd, cwd='/tmp', stdout=f, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, timeout=600).returncode
        except subprocess.TimeoutExpired:
            rc = 'timeout'
        tool, skill, subtype = first_skill(raw)
        os.remove(raw)   # 不保留原始输出
        rec = {'id': p['id'], 'config': c, 'run': r, 'expected': p.get('expected'),
               'triggered': skill or NONE, 'first_tool': tool, 'result_subtype': subtype,
               'exit_code': rc, 'secs': round(time.time() - t0, 1)}
        with lock:
            with open(a.out, 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')

    with ThreadPoolExecutor(max(1, a.parallel)) as ex:
        list(ex.map(run, jobs))
    os.rmdir(tmpdir)
    summarize(a.out, cfgs)


def summarize(out, cfgs):
    rows = [json.loads(l) for l in open(out, encoding='utf-8') if l.strip()]
    summary = {}
    for c in cfgs:
        rs = [r for r in rows if r['config'] == c]
        pos = [r for r in rs if r.get('expected')]
        neg = [r for r in rs if not r.get('expected')]
        summary[c] = {
            'hit': '%d/%d' % (sum(r['triggered'] == r['expected'] for r in pos), len(pos)),
            'wrong_skill': sum(r['triggered'] not in (NONE, r['expected']) for r in pos),
            'false_trigger': '%d/%d' % (sum(r['triggered'] != NONE for r in neg), len(neg)),
            'misses': sorted({'%s(期望 %s,先用了 %s)' % (r['id'], r['expected'], r['first_tool'])
                              for r in pos if r['triggered'] != r['expected']}),
        }
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
