import pandas as pd

from backend.app.services.relationship_detector import (
    normalize_name,
    is_candidate_key,
    names_are_related,
    calculate_match_ratio,
    find_orphan_values,
    detect_relationships,
)


def create_test_sheets():

    customers = pd.DataFrame({
        "Customer_ID": ["C001", "C002", "C003"],
        "Name": ["Ibrahima", "Amsa", "David"],
    })

    orders = pd.DataFrame({
        "Order_ID": ["O001", "O002", "O003"],
        "Customer_ID": ["C001", "C002", "C001"],
    })

    return {
        "Customers": customers,
        "Orders": orders,
    }


def test_normalize_name():

    assert normalize_name("Customer_ID") == "customerid"
    assert normalize_name("Référence") == "reference"


def test_candidate_key():

    series = pd.Series(["C001", "C002", "C003"])

    assert is_candidate_key(series) is True


def test_duplicate_key():

    series = pd.Series(["C001", "C001", "C003"])

    assert is_candidate_key(series) is False


def test_missing_key():

    series = pd.Series(["C001", None, "C003"])

    assert is_candidate_key(series) is False


def test_related_names():

    assert names_are_related(
        "Customer_ID",
        "ID",
        "Customers",
    ) is True


def test_french_relationship():

    assert names_are_related(
        "Fournisseur",
        "Code",
        "Fournisseurs",
    ) is True


def test_match_ratio():

    source = pd.Series(["C001", "C002", "C003"])

    target = pd.Series(["C001", "C002", "C003"])

    assert calculate_match_ratio(source, target) == 1.0


def test_partial_match_ratio():

    source = pd.Series(["C001", "C002", "C999", "C003"])

    target = pd.Series(["C001", "C002", "C003"])

    assert calculate_match_ratio(source, target) == 0.75


def test_orphan_values():

    source = pd.Series(["C001", "C002", "C999"])

    target = pd.Series(["C001", "C002"])

    assert find_orphan_values(
        source,
        target,
    ) == ["C999"]


def test_detect_relationships():

    sheets = create_test_sheets()

    report = detect_relationships(sheets)

    assert report["total_relationships"] == 1

    relationship = report["relationships"][0]

    assert relationship["source_table"] == "Orders"
    assert relationship["target_table"] == "Customers"
    assert relationship["match_percentage"] == 100.0

    assert (
        relationship["observed_cardinality"]
        == "many-to-one"
    )


def test_no_relationship():

    sheets = {
        "Products": pd.DataFrame({
            "Product_ID": ["P001", "P002"],
        }),
        "Customers": pd.DataFrame({
            "Customer_ID": ["C001", "C002"],
        }),
    }

    report = detect_relationships(sheets)

    assert report["total_relationships"] == 0


def test_human_validation():

    sheets = create_test_sheets()

    report = detect_relationships(sheets)

    relationship = report["relationships"][0]

    assert relationship["requires_human_review"] is True
    assert relationship["status"] == "pending_review"