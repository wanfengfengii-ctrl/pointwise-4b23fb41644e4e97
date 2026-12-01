import argparse
import sys

from service import ApiError, identifier, json_text, request_json


class DeviceFixture:
    def __init__(self, plot_url):
        self.plot_url = plot_url
        self._staged = {}

    def stage(self, attempt_id, outcome):
        identifier({'attempt_id': attempt_id}, 'attempt_id')
        if outcome not in ('inked', 'empty'):
            raise ValueError('outcome must be inked or empty')
        if self._staged.setdefault(attempt_id, outcome) != outcome:
            raise ValueError('a different outcome is already staged')

    def release(self, attempt_id):
        if attempt_id not in self._staged:
            raise ValueError('no outcome is staged for this attempt')
        return request_json(self.plot_url, '/outcomes', data={
            'attempt_id': attempt_id, 'outcome': self._staged[attempt_id],
        })


def main(argv=None):
    parser = argparse.ArgumentParser(description='Release one classroom fixture outcome')
    parser.add_argument('--plot-url', required=True)
    parser.add_argument('--attempt-id', required=True)
    parser.add_argument('--outcome', choices=('inked', 'empty'), required=True)
    args = parser.parse_args(argv)
    fixture = DeviceFixture(args.plot_url)
    try:
        fixture.stage(args.attempt_id, args.outcome)
        result = fixture.release(args.attempt_id)
    except ApiError as exc:
        print(json_text({'status': exc.status, **exc.response}), file=sys.stderr)
        return 1
    print(json_text(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
