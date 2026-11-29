from jobradar.dedupe import dedupe, normalize_company, normalize_title, same_job
from jobradar.models import Lead


def lead(title, company="Electric Power Engineers", location="Beirut", sid=None, **kw):
    return Lead(
        source=kw.pop("source", "test"),
        source_id=sid or title,
        title=title,
        company=company,
        location=location,
        **kw,
    )


def test_company_suffixes_are_ignored():
    assert normalize_company("Electric Power Engineers SAL") == "electric power engineers"
    assert normalize_company("Acme, Inc.") == normalize_company("ACME LLC")


def test_title_aliases():
    assert normalize_title("Sr. Full-Stack Eng") == "senior full stack engineer"
    assert normalize_title("Frontend Dev (m/f/d)") == "front end developer"


def test_same_job_across_sources():
    a = lead("Full Stack Engineer")
    b = lead(
        "Full-Stack Engineer", company="Electric Power Engineers SAL", location="Beirut, Lebanon"
    )
    assert same_job(a, b)


def test_different_roles_at_same_company_stay_separate():
    # The exact pair from a real LinkedIn alert email.
    assert not same_job(lead("Full Stack Engineer"), lead("Senior Software Engineer"))


def test_seniority_difference_is_not_a_duplicate():
    assert not same_job(lead("Software Engineer"), lead("Senior Software Engineer"))


def test_different_cities_are_not_duplicates():
    assert not same_job(
        lead("AI Engineer", location="Dubai"), lead("AI Engineer", location="Riyadh")
    )


def test_dedupe_keeps_the_lead_with_a_description():
    email = lead("Full Stack Engineer", sid="email", source="linkedin_email")
    page = lead("Full-Stack Engineer", sid="page", source="careers_page", description="x" * 100)
    result = dedupe([email, page])
    assert len(result) == 1
    assert result[0].source == "careers_page"
    assert result[0].also_seen_at == ["linkedin_email:email"]


def test_dedupe_preserves_order_and_unrelated_jobs():
    leads = [
        lead("A Role", company="One"),
        lead("B Role", company="Two"),
        lead("A Role", company="One", sid="dup"),
    ]
    result = dedupe(leads)
    assert [r.company for r in result] == ["One", "Two"]
