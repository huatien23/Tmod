#!/usr/bin/env python3
"""List every current Termux main recipe in bounded build batches."""

import json
import os
import sys
import urllib.request
from pathlib import Path

url = 'https://api.github.com/repos/termux/termux-packages/git/trees/master?recursive=1'
request = urllib.request.Request(url, headers={
    'User-Agent': 'Tmod-full-builder',
    'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
    'Accept': 'application/vnd.github+json',
})
with urllib.request.urlopen(request, timeout=60) as response:
    tree = json.load(response)
if tree.get('truncated'):
    raise RuntimeError('Termux recipe tree was truncated')
available = {entry['path'][9:-9] for entry in tree['tree']
             if entry['path'].startswith('packages/') and entry['path'].endswith('/build.sh')}
available.update(p.parent.name for p in Path(__file__).with_name('extra-recipes').glob('*/build.sh'))
if len(sys.argv) > 1 and sys.argv[1] == '--missing':
    from missing_recipes import missing_recipes
    recipes = missing_recipes((entry['path'] for entry in tree['tree']), available, os.environ['GITHUB_TOKEN'])
elif len(sys.argv) > 2 and sys.argv[1] == '--file':
    recipes = sorted(set(Path(sys.argv[2]).read_text().split()) & available)
else:
    recipes = sorted(available)
# GitHub Actions limits a matrix to 256 combinations.  The current Termux
# tree contains more than two thousand recipes, so group two recipes per job.
# The package workflow already loops over every name in each matrix entry and
# records failures separately for the continuation workflow.
# Keep each job short enough that one heavy recipe cannot time out the rest.
# This stays below GitHub's 256-combination matrix limit for the full tree.
recipes_per_job = 1 if sys.argv[1:2] == ["--file"] and len(recipes) <= 8 else 2
print(json.dumps([' '.join(recipes[i:i + recipes_per_job])
                  for i in range(0, len(recipes), recipes_per_job)]))
