from pathlib import Path
import pytest
from app.workbook import profile_workbook

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def workbook():
    return ROOT/"Marico_Synthetic_Data.xlsx"


@pytest.fixture(scope="session")
def source(workbook):
    return profile_workbook(workbook)


@pytest.fixture
def controller(workbook,tmp_path):
    from tests.conversation_helpers import make_controller
    return make_controller(workbook,tmp_path/'conversation.sqlite3')
