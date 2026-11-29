import json
import tempfile
import unittest
from pathlib import Path

from evaluation.audit_source_probe import live_fetch_seen


class SourceProbeAuditTests(unittest.TestCase):
    def test_failed_or_unrelated_fetch_is_not_live_evidence(self):
        url = 'https://fastapi.tiangolo.com/tutorial/security/'
        events = [
            {'type':'item.completed','item':{'type':'command_execution','command':'curl '+url,
                                             'exit_code':6,'aggregated_output':''}},
            {'type':'item.completed','item':{'type':'command_execution','command':'curl https://fastapi.tiangolo.com/other',
                                             'exit_code':0,'aggregated_output':'200'}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'trace.jsonl'
            path.write_text('\n'.join(json.dumps(x) for x in events)+'\n')
            self.assertFalse(live_fetch_seen(path,url))
            events.append({'type':'item.completed','item':{'type':'command_execution',
                'command':'curl '+url,'exit_code':0,'aggregated_output':'200'}})
            path.write_text('\n'.join(json.dumps(x) for x in events)+'\n')
            self.assertTrue(live_fetch_seen(path,url))


if __name__=='__main__':
    unittest.main()
