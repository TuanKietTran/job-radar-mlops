'''Smoke runner for Project Radar: run exactly the 25 selected tests.

Usage, from a radar source checkout:
  python radar/tests/run_smoke.py [--root RADAR_DIR] [--nodes FILE]
  python radar/tests/run_smoke.py --validate
  python radar/tests/run_smoke.py --dry-run

The runner never invents node IDs. It loads them from smoke_nodes.json,
requires exactly 25 unique explicit node IDs, and checks each one exists
as a test function in the source tree before launching pytest. It runs
pytest exactly once, with an argv array and no shell. Only
release_verification may run it, once, after the coordinator authorizes
the exact node list.
'''

import argparse
import json
import subprocess
import sys
from pathlib import Path

EXPECTED_COUNT = 25


def fail(message):
    print('smoke: error: ' + message, file=sys.stderr)
    raise SystemExit(2)


def load_nodes(nodes_path):
    try:
        data = json.loads(nodes_path.read_text(encoding='utf-8'))
    except OSError as exc:
        fail('cannot read nodes file ' + str(nodes_path) + ': ' + str(exc))
    except ValueError as exc:
        fail('nodes file is not valid JSON: ' + str(exc))
    if not isinstance(data, dict):
        fail('nodes file must be a JSON object')
    nodes = data.get('nodes')
    if not isinstance(nodes, list):
        fail('nodes file must contain a nodes list')
    declared = data.get('count')
    if declared is not None and declared != len(nodes):
        fail('declared count does not match nodes list length')
    return nodes


def check_node_shape(node):
    if not isinstance(node, str):
        return 'node is not a string'
    parts = node.split('::')
    if len(parts) != 2:
        return 'node must look like tests/test_x.py::test_y'
    rel, name = parts
    if not rel.startswith('tests/test_'):
        return 'node path must start with tests/test_'
    if not rel.endswith('.py'):
        return 'node path must end with .py'
    if not name.startswith('test_'):
        return 'test name must start with test_'
    for ch in rel:
        if not (ch.isalnum() or ch in '/._'):
            return 'node path contains an unexpected character'
    for ch in name:
        if not (ch.isalnum() or ch == '_'):
            return 'test name contains an unexpected character'
    return None


def validate(nodes, root):
    errors = []
    if len(nodes) != EXPECTED_COUNT:
        errors.append('expected 25 nodes, found ' + str(len(nodes)))
    seen = set()
    for node in nodes:
        if node in seen:
            errors.append('duplicate node: ' + node)
        seen.add(node)
        problem = check_node_shape(node)
        if problem is not None:
            errors.append(problem + ': ' + str(node))
            continue
        rel, name = node.split('::')
        path = root / rel
        if not path.is_file():
            errors.append('missing test file: ' + str(path))
            continue
        text = path.read_text(encoding='utf-8')
        if ('def ' + name + '(') not in text:
            errors.append('missing test function ' + name + ' in ' + str(path))
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description='Run the 25-test Radar smoke suite.')
    parser.add_argument('--root', default=None, help='radar source root (default: parent of tests dir)')
    parser.add_argument('--nodes', default=None, help='path to smoke_nodes.json')
    parser.add_argument('--pytest-bin', default=None, help='pytest binary (default: python -m pytest)')
    parser.add_argument('--validate', action='store_true', help='validate the selection and exit without running tests')
    parser.add_argument('--dry-run', action='store_true', help='print the pytest argv and exit without running tests')
    args = parser.parse_args(argv)
    script_dir = Path(__file__).resolve().parent
    root = Path(args.root).resolve() if args.root else script_dir.parent
    nodes_path = Path(args.nodes).resolve() if args.nodes else script_dir / 'smoke_nodes.json'
    nodes = load_nodes(nodes_path)
    print('smoke: ' + str(len(nodes)) + ' tests selected')
    errors = validate(nodes, root)
    if errors:
        for error in errors:
            print('smoke: error: ' + error, file=sys.stderr)
        raise SystemExit(2)
    if args.validate:
        print('smoke: selection valid (25 nodes)')
        return 0
    specs = [str(root / node.split('::')[0]) + '::' + node.split('::')[1] for node in nodes]
    if args.pytest_bin:
        cmd = [args.pytest_bin, '-q'] + specs
    else:
        cmd = [sys.executable, '-m', 'pytest', '-q'] + specs
    if args.dry_run:
        for part in cmd:
            print(part)
        return 0
    proc = subprocess.run(cmd, cwd=str(root))
    return proc.returncode


if __name__ == '__main__':
    raise SystemExit(main())
