from datetime import datetime
from pathlib import Path
import pytest
from pydantic import ValidationError
from app.contracts import ActionProposal, SummaryPlayback
from app.settings import load_settings


@pytest.mark.parametrize('payload', [
    {'action':'run_sql','note':'SELECT * FROM retailers'},
    {'action':'set_quantity','quantity':10,'retailer_id':'R999'},
    {'action':'set_quantity','quantity':1.5},
    {'action':'set_quantity','quantity':True},
    {'action':'set_quantity','quantity':0},
    {'action':'set_quantity','quantity':'15'},
])
def test_action_contract_rejects_unscoped_actions_and_ambiguous_types(payload):
    with pytest.raises(ValidationError):
        ActionProposal.model_validate(payload)


def test_summary_requires_matching_identifiers():
    with pytest.raises(ValidationError):
        SummaryPlayback(version=1,utterance_id='summary1')


def test_configuration_has_no_unearned_language_or_feature_claims():
    settings, root=load_settings(Path(__file__).resolve().parents[1]/'config.json')
    assert settings.simulation_time.isoformat()=='2026-11-20T17:00:00+05:30'
    assert settings.soft_deadline_ist.isoformat()=='2026-12-10T15:30:00+05:30'
    assert settings.verified_languages==[]
    assert settings.features.memory
    assert not settings.features.inbound and not settings.features.stock_updates
    assert (root/settings.workbook).is_file()
    with pytest.raises(ValidationError,match='explicit'):
        settings.model_copy().model_validate({**settings.model_dump(),'simulation_time':datetime(2026,11,20,17,0)})
