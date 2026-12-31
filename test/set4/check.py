"""Run all four groups of model-only challenges sequentially."""
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    for group in ('direct', 'fieldbus', 'peripheral', 'radio'):
        print('Model checks for', group, flush=True)
        target = Path(__file__).with_name('check_' + group + '.py')
        subprocess.run([sys.executable, '-IB', target], check=True)
