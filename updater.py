"""Git-backed updates for a persistent local install. No embedded credentials."""
import json
import os
from pathlib import Path
import subprocess
import sys

VERSION='3.0.0'
ROOT=Path(__file__).resolve().parent


def git(root,*args):
    env={**os.environ,'GIT_TERMINAL_PROMPT':'0','GCM_INTERACTIVE':'Never'}
    p=subprocess.run(['git','-C',str(root),*args],capture_output=True,text=True,timeout=40,env=env)
    if p.returncode: raise RuntimeError((p.stderr or p.stdout).strip()[-700:])
    return p.stdout.strip()


def info(root=ROOT,check=False):
    result={'version':VERSION,'mode':'archive','connected':False,'available':False,
            'message':'Automatic updates are not connected. A GitHub repository is needed for the one-time Git installation.'}
    if not (root/'.git').exists(): return result
    try:
        remote=git(root,'remote','get-url','origin')
        from urllib.parse import urlparse
        parsed=urlparse(remote)
        if parsed.username or parsed.password: raise RuntimeError('Remove credentials embedded in the remote URL; use Git Credential Manager.')
        # Only a user-configured HTTPS GitHub origin is used for the supported update flow.
        import re
        if not re.fullmatch(r'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?',remote):
            raise RuntimeError('The updater supports HTTPS GitHub repository origins only.')
        result.update(mode='git',connected=True,repository=remote)
        if git(root,'status','--porcelain','--untracked-files=no'):
            result.update(message='Local source changes detected. Updates paused to preserve your edits.',blocked=True)
            return result
        branch=git(root,'symbolic-ref','--short','HEAD')
        if check: git(root,'fetch','origin',branch)
        current=git(root,'rev-parse','HEAD')
        latest=git(root,'rev-parse','origin/'+branch)
        result.update(available=current!=latest,commit=current[:8],branch=branch)
        result['message']='Update available. Close and reopen Yasar Cut to apply it.' if current!=latest else 'You are up to date.'
    except Exception as e: result.update(message=str(e),error=True)
    return result


def apply(root=ROOT):
    state=info(root,check=True)
    if not state.get('connected') or state.get('error') or state.get('blocked') or not state.get('available'): return state
    current=git(root,'rev-parse','HEAD')
    checkpoint=root/'.yasarcut';checkpoint.mkdir(exist_ok=True)
    (checkpoint/'previous-commit.txt').write_text(current)
    # Never reset, delete user data, or overwrite local modifications.
    git(root,'merge','--ff-only','origin/'+state['branch'])
    state.update(applied=True,message='Source updated. Dependencies will be refreshed if required.')
    return state

if __name__=='__main__':
    try: print(json.dumps(apply() if '--apply' in sys.argv else info(check='--check' in sys.argv)))
    except Exception as e:
        # Updates must not prevent an installed version from starting offline.
        print(json.dumps({'error':True,'message':str(e)}))
