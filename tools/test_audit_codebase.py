# Watermark: Living_Sin (intricos777-dot) + AI agents (Hermes, Lia, opencode) - collaborative work
# Copyright (c) 2026 Living Sin (intricos777-dot) + AI agents (Hermes, Lia, opencode) - collaborative work
# Licensed under Living Sin Proprietary License (LSPL-1.0)
# See LICENSE file for details.
import subprocess, sys, os
bad = '''
import os
def f(x=[]):
    try:
        pass
    except Exception:
        pass
    if x == None:
        return 1
    return 2
'''
good = '''
import os
def f(x=None):
    try:
        return 1
    except ValueError as e:
        raise
    except Exception as e:
        print(e)
        return 2
    if x is None:
        return 3
    return 4
'''
open('/tmp/bad_sample.py','w').write(bad)
open('/tmp/good_sample.py','w').write(good)
sys.path.insert(0,'/home/livings/Projects/_inventory')
import audit
from pathlib import Path
b = audit.check_python(Path('/tmp/bad_sample.py'))
g = audit.check_python(Path('/tmp/good_sample.py'))
print("BAD file findings:")
for k,d in b: print("   ", k, "|", d)
print("GOOD file findings:", g if g else "none (correct)")
kinds_b = {k for k,_ in b}
assert 'py-mutable-default' in kinds_b, "missed mutable default"
assert 'py-equality-none' in kinds_b, "missed == None"
assert 'py-swallowed-except' in kinds_b, "missed broad except"
assert not g, "false positive on clean file: %s" % g
print("AUDIT SELFTEST PASS")
