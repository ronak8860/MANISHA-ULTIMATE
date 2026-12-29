import pytest
from manisha.core.tasks import TaskStore

def test_add_trims_and_defaults_pending(tmp_path):
    store=TaskStore(tmp_path/'db.sqlite'); store.add('  Pack orders  ')
    assert store.list()[0][1:] == ('Pack orders','pending')

def test_rejects_blank_title(tmp_path):
    store=TaskStore(tmp_path/'db.sqlite')
    with pytest.raises(ValueError): store.add('   ')

def test_status_update_and_invalid_status(tmp_path):
    store=TaskStore(tmp_path/'db.sqlite'); task_id=store.add('Check stock')
    store.set_status(task_id,'completed')
    assert store.list()[0][2]=='completed'
    with pytest.raises(ValueError): store.set_status(task_id,'unknown')

def test_missing_task_raises(tmp_path):
    store=TaskStore(tmp_path/'db.sqlite')
    with pytest.raises(KeyError): store.set_status(999,'completed')
