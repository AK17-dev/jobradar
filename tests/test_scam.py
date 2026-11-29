from jobradar.models import Lead
from jobradar.scam import check_rules


def posting(description, title="Developer", company="Acme"):
    return Lead(source="test", source_id="1", title=title, company=company, description=description)


SCAM = (
    "Earn big from home! No experience needed, $9,000/month. No interview needed. "
    "To start, pay a one-time training fee of $150. Contact our HR manager only on "
    "Telegram or email globaltech.hiring@gmail.com. Limited spots, reply within 24 hours!"
)


def test_obvious_scam_is_flagged_high():
    verdict = check_rules(posting(SCAM))
    codes = {f.code for f in verdict.flags}
    assert codes == {
        "asks_for_payment",
        "off_platform_contact",
        "free_email_domain",
        "unrealistic_pay",
        "pressure_tactics",
    }
    assert verdict.probability > 0.9


def test_normal_posting_has_no_flags():
    verdict = check_rules(
        posting(
            "We are hiring a backend engineer with 3+ years of Python. Salary $5,500/month. "
            "Apply through our careers page."
        )
    )
    assert verdict.flags == []
    assert verdict.probability == 0


def test_one_weak_flag_does_not_block():
    # Small companies do use Gmail. That alone must not block the job.
    verdict = check_rules(
        posting("Junior React developer. Send your portfolio to studio.jobs@gmail.com")
    )
    assert [f.code for f in verdict.flags] == ["free_email_domain"]
    assert verdict.probability < 0.5


def test_high_pay_alone_is_not_unrealistic():
    verdict = check_rules(posting("Senior staff engineer, $12,000/month, 10+ years required."))
    assert verdict.flags == []
