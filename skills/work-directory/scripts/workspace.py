#!/usr/bin/env python3
"""Create task directories and inspect a workspace without deleting data."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

DEFAULT_LAYOUT = Path(__file__).resolve().parents[1] / 'assets' / 'workspace-layout.example.json'


def config(root):
    layout = root / '.workspace-layout.json'
    if not layout.exists() and not layout.is_symlink():
        layout = DEFAULT_LAYOUT
    return json.loads(layout.read_text(encoding='utf-8'))


def directories(parent):
    if not parent.is_dir() or parent.is_symlink():
        return []
    return sorted(p for p in parent.iterdir() if not p.is_symlink() and p.is_dir())


def task_status(path):
    readme = path / 'README.md'
    if not readme.is_symlink() and readme.is_file():
        with readme.open(encoding='utf-8', errors='replace') as stream:
            text = stream.read(4096)
        match = re.search(r'^status:\s*(active|blocked|done|unreviewed)\s*$', text, re.M)
        if match:
            return match.group(1)
    return 'unreviewed'


def link(root, path, base):
    return f'[{path.relative_to(root)}]({quote(os.path.relpath(path, base), safe="/.-_")})'


def contains_worktree(path):
    for directory, _, files in os.walk(path):
        if '.git' in files:
            return Path(directory) != path
    return False


def environment_issues(root, cfg):
    issues = []
    registered = set()
    for name, info in cfg.get('python_environments', {}).items():
        relative = Path(info['path'])
        if relative != Path('.venvs') / name or len(relative.parts) != 2:
            issues.append(f'Invalid shared environment path: {name}')
            continue
        path = root / relative
        registered.add(path)
        if not (path / 'pyvenv.cfg').is_file() or not (path / 'bin/python').is_file():
            issues.append(f'Missing or broken environment: {relative}')
        if not (root / info['requirements']).is_file():
            issues.append(f'Missing dependency snapshot: {name}')
    container = root / '.venvs'
    if container.is_dir():
        for path in container.iterdir():
            if path.is_dir() and path not in registered:
                issues.append(f'Unregistered environment directory: {path.relative_to(root)}')
    return issues


def audit(root, write_index=False):
    cfg = config(root)
    allowed = set(cfg['managed_entries'] + cfg['preserved_entries'])
    aliases = cfg['compatibility_links']
    allowed.update(aliases)
    unexpected = sorted(p.name for p in root.iterdir() if p.name not in allowed)
    bad_links = []
    for name, destination in aliases.items():
        p = root / name
        if not p.is_symlink() or not p.exists() or p.resolve() != (root / destination).resolve():
            bad_links.append(name)
    for name, destination in cfg.get('tool_links', {}).items():
        p = root / name
        if not p.is_symlink() or not p.exists() or p.resolve() != Path(destination).resolve():
            bad_links.append(name)
    for group in ['project_links', 'bin_links']:
        for name, destination in cfg.get(group, {}).items():
            p = root / name
            if not p.is_symlink() or not p.exists() or p.resolve() != (root / destination).resolve():
                bad_links.append(name)
    tasks = directories(root / 'tasks')
    statuses = {str(p.relative_to(root)): task_status(p) for p in tasks}
    env_issues = environment_issues(root, cfg)
    result = {'unexpected_top_level': unexpected, 'broken_or_changed_links': bad_links,
              'python_environment_issues': env_issues,
              'top_level_entries': len(list(root.iterdir())),
              'visible_top_level_entries': sum(not p.name.startswith('.') for p in root.iterdir()),
              'tasks': statuses, 'compatibility_links': len(aliases)}
    if write_index:
        base = root / 'docs'
        index = base / 'workspace-index.md'
        if base.is_symlink() or index.is_symlink():
            raise SystemExit('Refusing to write through a symlink in the index path.')
        base.mkdir(exist_ok=True)
        lines = ['# Work 目录索引', '', f'更新日期：{date.today().isoformat()}。由工作目录管家的 `audit --write-index` 生成。',
                 '', '任务状态来自各自 README；`unreviewed` 表示尚未核实，不能据此删除。', '', '## 任务', '', '| 目录 | 状态 |', '| --- | --- |']
        lines += [f'| {link(root, p, base)} | {statuses[str(p.relative_to(root))]} |' for p in tasks]
        lines += ['', '## 保留原位的活跃任务', '']
        lines += [f'- {link(root, root / p, base)}：{reason}' for p, reason in cfg['pinned_tasks'].items()]
        lines += ['', '## 主项目', '']
        repos = [p for p in root.iterdir() if not p.is_symlink() and p.is_dir() and (p / '.git').exists()]
        repos += directories(root / 'projects')
        lines += [f'- {link(root, p, base)}' for p in sorted(repos)]
        if cfg.get('project_containers'):
            lines += ['', '其他项目容器：' + ', '.join(link(root, root / p, base) for p in cfg['project_containers'])]
        lines += ['', '## 常用项目（长期保留顶层）', '']
        lines += [f'- {link(root, root / name, base)}：{reason}' for name, reason in cfg.get('pinned_projects', {}).items()]
        lines += ['', '## 分类入口', '']
        names = ['projects', 'worktree', 'docs', 'docs/operations', 'scripts', 'artifacts', 'archive', 'scratch']
        if (root / 'bin').exists(): names.insert(0, 'bin')
        if (root / '.venvs').exists(): names.append('.venvs')
        lines += [f'- {link(root, root / name, base)}' for name in names if (root / name).exists()]
        grouped = [p for p in directories(root / 'worktree')
                   if not (p / '.git').exists() and contains_worktree(p)]
        if grouped:
            lines += ['', '## 开发 worktree（按原仓库）', '']
            lines += [f'- {link(root, p, base)}' for p in sorted(grouped)]
        if cfg.get('python_environments'):
            lines += ['', '## 已登记的通用 Python 环境', '', '| 环境 | Python | 用途 | 依赖快照 |', '| --- | --- | --- | --- |']
            lines += [f'| {link(root, root / info["path"], base)} | {info["python"]} | {info["purpose"]} | {link(root, root / info["requirements"], base)} |'
                      for info in cfg['python_environments'].values()]
        lines += ['', '## 旧路径兼容入口', '', '新工作使用目标路径；旧入口保留用于兼容既有调用。', '', '| 旧路径 | 规范位置 |', '| --- | --- |']
        lines += [f'| `{name}` | {link(root, root / dest, base)} |' for name, dest in sorted(aliases.items())]
        if cfg.get('relocated_paths'):
            lines += ['', '## 历史路径对照', '', '这里只记录原位置；除上表明确列出的兼容入口外，旧路径已退役。历史日志保留原文，查找内容时使用下列新路径。', '', '| 原路径 | 新位置 |', '| --- | --- |']
            lines += [f'| `{name}` | {link(root, root / dest, base)} |' for name, dest in sorted(cfg['relocated_paths'].items())]
        lines += ['', '## 需要关注', '', f'- 未分类顶层条目：{", ".join(unexpected) or "无"}', f'- 失效或被改写的兼容链接：{", ".join(bad_links) or "无"}',
                  f'- Python 环境登记问题：{"; ".join(env_issues) or "无"}', '']
        index.write_text('\n'.join(lines), encoding='utf-8')
        result['index'] = str(index)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if unexpected or bad_links or env_issues else 0


def new_task(root, topic, day):
    config(root)
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', topic):
        raise SystemExit('Topic must be lowercase words/numbers separated by hyphens.')
    try:
        day = date.fromisoformat(day).isoformat()
    except ValueError:
        raise SystemExit('Date must be a valid YYYY-MM-DD date.')
    if (root / 'tasks').is_symlink():
        raise SystemExit('Refusing to create a task through a symlink.')
    task = root / 'tasks' / f'{day}-{topic}'
    try:
        task.mkdir(parents=True)  # Never overwrite an existing task.
    except FileExistsError:
        raise SystemExit(f'Task already exists; reuse it: {task}')
    (task / 'README.md').write_text(
        f'---\nstatus: active\ncreated: {day}\n---\n\n# {topic}\n\n'
        '## 目标\n\n待填写。\n\n## 关联入口\n\n'
        '- 仓库 / worktree：待填写\n- 分支 / commit：按需要记录\n\n'
        '## 结果与证据\n\n尚未完成；产物保存在本任务目录，外部证据保留链接或资源 ID。\n\n'
        '## 下一步\n\n待填写。\n', encoding='utf-8')
    print(task)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, help='Existing workspace root directory')
    sub = parser.add_subparsers(dest='command', required=True)
    check = sub.add_parser('audit', help='Read-only inventory; optionally refresh the index')
    check.add_argument('--write-index', action='store_true')
    create = sub.add_parser('new-task', help='Create a dated task directory; never overwrite')
    create.add_argument('topic')
    create.add_argument('--date', default=date.today().isoformat())
    args = parser.parse_args()
    if not args.root.strip():
        parser.error('--root cannot be empty')
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        parser.error('--root must be an existing directory')
    if args.command == 'audit':
        return audit(root, args.write_index)
    new_task(root, args.topic, args.date)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
