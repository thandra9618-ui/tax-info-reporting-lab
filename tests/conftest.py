import pandas as pd
import pytest

from tir import run_all
from tir.config import DATA, OUT


@pytest.fixture(scope="session")
def analysis():
    return run_all.run(regenerate=True)


@pytest.fixture(scope="session")
def x(analysis):
    return pd.read_csv(OUT / "withholding_by_payment.csv", keep_default_na=False)


@pytest.fixture(scope="session")
def key(analysis):
    return pd.read_csv(DATA / "_answer_key.csv")


@pytest.fixture(scope="session")
def rv(analysis):
    return pd.read_csv(OUT / "documentation_review.csv", keep_default_na=False)
