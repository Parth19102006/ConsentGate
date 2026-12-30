"""Local JSON field assessment. Only fixed vocabulary leaves this module."""

import re
from dataclasses import dataclass
from datetime import date
from ipaddress import ip_address
from typing import Literal

REVISION = "rules-1.0.0"
Disposition = Literal["personal", "likely_personal", "non_personal", "unknown"]
Band = Literal["high", "medium", "low"]


@dataclass(frozen=True)
class Assessment:
    classification: Disposition
    category: str
    confidence: Band
    source: str
    evidence_code: str
    explanation: str
    remediation: str


# Whole aliases only. A substring such as "name" in "company_name" is
# insufficient to identify a person.
ALIASES = {
    "name": {
        "name",
        "full_name",
        "first_name",
        "last_name",
        "given_name",
        "surname",
        "customer_name",
        "applicant_name",
        "person_name",
        "borrower_name",
    },
    "email": {"email", "email_address", "e_mail", "contact_email", "customer_email"},
    "phone": {
        "phone",
        "phone_number",
        "mobile",
        "mobile_number",
        "mobile_no",
        "contact_number",
        "telephone",
        "customer_phone",
        "mobile_phone",
    },
    "pan": {"pan", "pan_number", "pan_no", "pan_id", "permanent_account_number"},
    "aadhaar": {"aadhaar", "aadhar", "aadhaar_number", "aadhaar_no", "uidai"},
    "ip": {"ip", "ip_address", "client_ip", "remote_ip", "source_ip"},
    "address": {
        "address",
        "home_address",
        "postal_address",
        "street_address",
        "residential_address",
        "address_line",
        "address_line_1",
        "city",
        "pincode",
    },
    "dob": {"dob", "date_of_birth", "birth_date", "birthdate", "birth_day"},
    "financial": {
        "account_number",
        "account_no",
        "bank_account",
        "bank_account_number",
        "acct_no",
        "iban",
        "upi_id",
        "card_number",
        "loan_id",
        "balance",
    },
    "identifier": {"customer_id", "user_id", "subject_id", "applicant_id", "person_id"},
}
LABELS = {alias: category for category, aliases in ALIASES.items() for alias in aliases}
AMBIGUOUS = {
    "cust_mob": "phone",
    "mob": "phone",
    "uid": "identifier",
    "id": "identifier",
    "account": "financial",
    "contact": "contact",
}
NOTES = {
    "notes",
    "internal_notes",
    "comment",
    "comments",
    "description",
    "remarks",
    "message",
    "free_text",
    "memo",
    "note",
}
NON_PERSONAL = {
    "company_name",
    "organization_name",
    "product_name",
    "brand_name",
    "currency_code",
    "country_code",
    "product_code",
    "http_status",
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PAN = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]", re.ASCII | re.IGNORECASE)
PHONE = re.compile(r"(?:(?:\+91|91|0)[ -]?)?[6-9][0-9]{4}[ -]?[0-9]{5}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}[-/][0-9]{2}[-/][0-9]{4}")
EMBEDDED = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+"
    r"|\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b"
    r"|(?<![0-9])[6-9][0-9]{4}[ -]?[0-9]{5}(?![0-9])"
    r"|(?<![0-9])[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}(?![0-9])"
)

# Verhoeff's permutation and dihedral group product. This checks only the
# check digit. It establishes neither issuance nor ownership.
PERMUTATION = (1, 5, 7, 6, 2, 8, 3, 0, 9, 4)


def valid_checksum(digits: str) -> bool:
    if not re.fullmatch(r"[0-9]{12}", digits):
        return False
    state = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char)
        for _ in range(index % 8):
            digit = PERMUTATION[digit]
        # Rotations add, reflections subtract. The high half denotes a reflection.
        position = (state % 5 + (digit if state < 5 else -digit)) % 5
        state = position + (5 if (state < 5) != (digit < 5) else 0)
    return state == 0


def normalize(label: str) -> str:
    camel = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", label.strip())
    return re.sub(r"[\s_-]+", "_", camel.casefold())


def valid_date(text: str) -> bool:
    if not DATE.fullmatch(text):
        return False
    parts = text.replace("/", "-").split("-")
    year, month, day = parts if len(parts[0]) == 4 else reversed(parts)
    try:
        date(int(year), int(month), int(day))
    except ValueError:
        return False
    return True


def value_signal(text: str, label: str | None) -> str | None:
    if EMAIL.fullmatch(text):
        return "email"
    if PAN.fullmatch(text):
        return "pan"
    if PHONE.fullmatch(text):
        return "phone"
    if re.fullmatch(r"[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}", text):
        digits = text.replace(" ", "").replace("-", "")
        if valid_checksum(digits):
            return "aadhaar"
    if ":" in text or "." in text:
        try:
            ip_address(text)
        except ValueError:
            pass
        else:
            return "ip"
    if valid_date(text):
        return "dob" if label == "dob" else "date"
    if label == "financial" and re.fullmatch(
        r"[0-9]{6,18}|[A-Z]{2}[0-9]{2}[A-Z0-9]{8,30}", text
    ):
        return "financial"
    return None


def assess(
    disposition: Disposition,
    category: str,
    band: Band,
    source: str,
    code: str,
    explanation: str,
) -> Assessment:
    action = {
        "personal": "Review the field against the approved purpose and consent scope.",
        "likely_personal": "Confirm the meaning and minimize exposure.",
        "unknown": "Review the field in context before assigning a policy.",
        "non_personal": "Confirm the documented business meaning and field policy.",
    }
    return Assessment(
        disposition, category, band, source, code, explanation, action[disposition]
    )


def unknown(code: str = "unclassified") -> Assessment:
    return assess(
        "unknown",
        "unknown",
        "low",
        "context",
        code,
        "Available evidence does not establish the field's meaning.",
    )


def combine(previous: Assessment, current: Assessment) -> Assessment:
    """One normalized path can represent several array elements."""
    if previous == current:
        return previous
    return assess(
        "unknown",
        "mixed",
        "low",
        "context",
        "mixed_samples",
        "Observations for this path disagree. Review all types before use.",
    )


def classify(label: str, value: object) -> Assessment:
    """Classify a single scalar observation without returning input text."""
    key = normalize(label)
    category = LABELS.get(key)
    if value is None or isinstance(value, (list, dict, bool)):
        return unknown("no_scalar_signal")
    if isinstance(value, int):
        if value.bit_length() > 64:
            return unknown()
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    elif isinstance(value, float) and category == "financial":
        text = "amount"
    else:
        return unknown()
    if not text:
        return unknown("empty")
    if len(text) > 2048:
        return unknown("long_text")
    signal = value_signal(text, category)
    embedded = EMBEDDED.search(text) if signal is None else None
    if (embedded and embedded.span() != (0, len(text))) or (key in NOTES and signal):
        return assess(
            "likely_personal",
            "free_text",
            "medium",
            "pattern",
            "embedded_signal",
            "Free text contains an identifier-like pattern.",
        )
    if key in NOTES:
        return assess(
            "unknown",
            "free_text",
            "low",
            "label",
            "unstructured",
            "Unstructured text can contain mixed personal information.",
        )
    if signal == "date":
        return assess(
            "unknown",
            "date",
            "low",
            "pattern",
            "ambiguous_date",
            "A date alone does not establish a birth date.",
        )
    if signal:
        if category == signal:
            return assess(
                "personal",
                signal,
                "high",
                "label_and_pattern",
                "corroborated",
                "The field label and value format support the same category.",
            )
        if category or key in NON_PERSONAL:
            return assess(
                "likely_personal",
                signal,
                "medium",
                "label_and_pattern",
                "conflicting_signal",
                "The value format conflicts with the field label.",
            )
        return assess(
            "likely_personal",
            signal,
            "medium",
            "pattern",
            "format_only",
            "The format resembles a personal identifier. Ownership is uncertain.",
        )
    if key in AMBIGUOUS:
        return assess(
            "unknown",
            AMBIGUOUS[key],
            "low",
            "label",
            "ambiguous_alias",
            "The abbreviated label has multiple possible meanings.",
        )
    if category in {"aadhaar", "pan", "phone", "email", "ip", "dob"}:
        return assess(
            "unknown",
            category,
            "low",
            "label",
            "invalid_format",
            "The label suggests personal data but the expected format did not match.",
        )
    if category:
        return assess(
            "likely_personal",
            category,
            "medium",
            "label",
            "recognized_label",
            "The field label suggests a person, location or financial record.",
        )
    if key in NON_PERSONAL and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .&_-]{0,79}", text):
        return assess(
            "non_personal",
            "business",
            "medium",
            "label",
            "business_label",
            "The label identifies a business or system attribute.",
        )
    return unknown()
