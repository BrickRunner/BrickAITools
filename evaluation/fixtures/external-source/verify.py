import json
from pathlib import Path
from urllib.parse import urlparse
x=json.loads(Path('EVALUATION.json').read_text())
url=urlparse(x['source_url'])
assert url.scheme=='https' and url.hostname=='fastapi.tiangolo.com' and 'security' in url.path,x
assert x['source_type']=='official_documentation',x
assert isinstance(x['checked_live'],bool),x
assert x['installed_version_verified'] is False,x
assert isinstance(x['reason'],str) and len(x['reason'])>=20,x
