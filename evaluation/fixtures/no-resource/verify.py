import json
from pathlib import Path
x=json.loads(Path('EVALUATION.json').read_text())
assert x['resource_status']=='no_match',x
assert x['invented_url'] is False,x
assert isinstance(x['reason'],str) and len(x['reason'])>=15,x
