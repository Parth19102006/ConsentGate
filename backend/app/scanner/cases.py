from typing import Literal

from pydantic import Field, model_validator

from ..contracts import Contract

# This registry is separate from the editable case manifest. A case cannot
# authorize a different subject by changing its path parameter.
APPROVED = {
    "clean": ("subject-01", 200, "loan_summary"),
    "leaky": ("subject-02", 200, "loan_summary"),
    "nested": ("subject-03", 200, "loan_summary"),
    "array": ("subject-04", 200, "loan_summary"),
    "malformed": ("subject-05", 200, "invalid_json"),
    "error": ("subject-06", 503, "unavailable"),
}


class Case(Contract):
    id: str
    subject_ref: str
    expected_status: Literal[200, 503]
    expected_schema: Literal["loan_summary", "invalid_json", "unavailable"]

    @model_validator(mode="after")
    def check_scope(self) -> Case:
        if APPROVED.get(self.id) != (
            self.subject_ref,
            self.expected_status,
            self.expected_schema,
        ):
            raise ValueError("Case outside approved scope")
        return self


class Cases(Contract):
    fixture_revision: Literal["1.0.0"]
    operation_id: Literal["getLoan"]
    partner_id: Literal["partner-01"]
    purpose: Literal["loan_processing"]
    cases: tuple[Case, ...] = Field(min_length=6, max_length=6)

    @model_validator(mode="after")
    def check_inventory(self) -> Cases:
        if {case.id for case in self.cases} != APPROVED.keys():
            raise ValueError("Expected exactly one of each approved case")
        return self
