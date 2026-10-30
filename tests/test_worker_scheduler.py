"""Queue scheduling does not need a database or a running worker process."""
from workers import runner


def test_continuous_thumbnail_backlog_does_not_starve_other_queues(monkeypatch):
    calls = []

    def work(root, name):
        calls.append(name)
        return True

    monkeypatch.setattr(runner, 'run_one_queue', work)
    cursor = 0
    for _ in range(len(runner.ALL_QUEUES) * 2):
        worked, cursor = runner.poll_once('unused', 'all', cursor)
        assert worked
    assert calls == list(runner.ALL_QUEUES) * 2


def test_analysis_process_is_separate_from_general_process(monkeypatch):
    calls = []
    monkeypatch.setattr(runner, 'run_one_queue', lambda root, name: calls.append(name) or True)
    assert runner.poll_once('unused', 'general', 0)[0]
    assert calls == [runner.GENERAL_QUEUES[0]]
    calls.clear()
    assert runner.poll_once('unused', 'analysis', 0)[0]
    assert calls == [runner.ANALYSIS_QUEUES[0]]
    calls.clear()
    assert runner.poll_once('unused', 'local-tags', 0)[0]
    assert calls == ['local_tags']
    calls.clear()
    assert runner.poll_once('unused', 'metadata', 0)[0]
    assert calls == ['metadata']


def test_failed_queue_backs_off_without_blocking_neighbors(monkeypatch):
    calls = []
    clock = [10.0]
    monkeypatch.setattr(runner.time, 'monotonic', lambda: clock[0])

    def work(root, name):
        calls.append(name)
        if name == runner.GENERAL_QUEUES[0]:
            raise RuntimeError('queue failed')
        return name == runner.GENERAL_QUEUES[1]

    monkeypatch.setattr(runner, 'run_one_queue', work)
    failures = {}
    assert runner.poll_once('unused', 'general', 0, failures) == (True, 2)
    assert calls[:2] == list(runner.GENERAL_QUEUES[:2])
    calls.clear()
    assert runner.poll_once('unused', 'general', 0, failures) == (True, 2)
    assert runner.GENERAL_QUEUES[0] not in calls
    clock[0] = 15.0
    calls.clear()
    assert runner.poll_once('unused', 'general', 0, failures) == (True, 2)
    assert calls[:2] == list(runner.GENERAL_QUEUES[:2])
