from pathlib import Path

import pytest

from app.ingest.chunker import chunk_book
from app.ingest.parser import parse_pdf

FIXTURE = Path(__file__).parent / "fixtures" / "UniversityPhysicsVolume2-OP.pdf"
pytestmark = pytest.mark.skipif(not FIXTURE.exists(), reason="fixture PDF not downloaded")


@pytest.fixture(scope="module")
def chunks():
    return chunk_book(parse_pdf(FIXTURE))


def test_header_and_footer_removed(chunks):
    page = [c for c in chunks if c.pdf_page == 300]
    assert page
    assert not page[0].text.startswith("290")
    assert all("available for free at http://cnx.org" not in c.text for c in page)


def test_chunks_carry_both_page_numbers(chunks):
    page = [c for c in chunks if c.pdf_page == 300]
    assert all(c.printed_page == "290" for c in page)
    assert all(len(c.text) <= 1300 for c in page)


def test_chunk_ids_are_unique(chunks):
    assert len({c.chunk_id for c in chunks}) == len(chunks)