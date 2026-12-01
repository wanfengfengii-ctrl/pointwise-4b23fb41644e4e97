import io
import json
from contextlib import redirect_stderr, redirect_stdout

from issue.teacher_http import main as teacher_main
from tests.support import ClassroomTests, stroke


class IssueTests(ClassroomTests):
    def test_frozen_revision(self):
        room = self.room
        room.mount()
        draft = room.preview([stroke('A')])
        release = room.freeze(draft['draft_id'])
        path = room.directory / 'revised.json'
        args = ['revise', '--db', str(room.teacher_db), '--draft-id', draft['draft_id'], '--input', str(path)]
        path.write_text(json.dumps({'strokes': [stroke('A', color='red')]}), encoding='utf-8')
        result = io.StringIO()
        with redirect_stdout(result):
            self.assertEqual(teacher_main(args), 0)
        revised = json.loads(result.getvalue())
        self.assertEqual(revised['revision'], 2)
        self.assertEqual(revised['strokes'][0]['color'], 'red')
        path.write_text(json.dumps({'strokes': [stroke('A', end=(11, 1))]}), encoding='utf-8')
        errors = io.StringIO()
        with redirect_stderr(errors):
            self.assertEqual(teacher_main(args), 1)
        self.assertEqual(json.loads(errors.getvalue())['stroke_ids'], ['A'])
        self.assertEqual(room.teacher(f"/previews/{draft['draft_id']}"), revised)
        newest = room.freeze(draft['draft_id'])
        self.assertEqual(newest['strokes'][0]['color'], 'red')
        self.assertNotEqual(newest['release_id'], release['release_id'])
        self.assertEqual(room.teacher(f"/releases/{release['release_id']}"), release)
        ticket = room.ticket(release['release_id'])
        self.assertEqual(ticket['release']['strokes'][0]['color'], 'black')
        self.assertEqual(ticket['release'], release)
        task = room.pickup(ticket)
        self.assertEqual(room.begin(task['task_id'], 't-a', 'A')['stroke']['color'], 'black')
