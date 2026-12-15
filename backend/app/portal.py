"""NCRP citizen-portal fields, optional (owner decisions 14 Dec 2026; docs/NCRP_PORTAL_FIELDS.md, DECISIONS C29).

PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Names and value lists come from the owner's capture of the citizen form on
cybercrime.gov.in (input_ncrp/, 13 Dec 2026). The portal shows what a citizen types, not the police download file.

Layout A: one XLSX with a Complaints sheet (one row per complaint, mapped by gov.mapping_profile as before) and up to
four child sheets joined by Acknowledgement_No. Child sheet columns use the codes below; every column is optional.
"""

from __future__ import annotations

ACK = "Acknowledgement_No"
MAIN_SHEET = "Complaints"

PAYMENT_MODES = ("Credit Card", "Debit Card", "IMPS", "NEFT", "RTGS", "UPI", "Wallet")
PLATFORMS = ("Email", "Facebook", "Instagram", "LinkedIn", "Mobile App", "Other", "Snapchat", "Telegram", "Twitter",
             "Website Url", "WhatsApp", "Youtube")
DOCUMENT_TYPES = ("Bank Account Number", "Driving License", "Email", "Gov. Issued Card", "International Call",
                  "Landline Call", "Mobile Number", "Other", "PAN Card", "Social Media Profile URL", "URL", "Voter Card",
                  "WhatsApp Call")
RAISED_BY = ("Self", "On behalf of someone known to me")
YES_NO = {"yes": True, "no": False}

# Child sheets: column codes. Columns marked DISCARD are accepted but never stored (victim's personal data that
# THADAM does not need).
CHILD_SHEETS: dict[str, tuple[str, ...]] = {
    "Payments": ("Mode_of_Payment", "Bank", "Wallet", "Account_No", "Wallet_ID", "Transaction_ID_UTR", "Amount",
                 "Transaction_Date", "VPA_UPI_ID", "Reference_No", "Card_First_Six", "Card_Last_Four", "Card_Length",
                 "Card_Holder_Mobile", "Card_Holder_Email"),
    "Crypto": ("Asset", "Asset_Quantity", "Current_Value_INR", "Blockchain_Network", "Victim_Wallet_Type",
               "Victim_Wallet_Name", "Mode_of_Transfer", "Victim_Exchange", "Suspect_Exchange", "Sender_Wallet_Address",
               "Receiver_Wallet_Address", "Transaction_Hash", "Transfer_Amount_INR", "Date_of_Transfer"),
    "Incident_Platforms": ("Platform", "Platform_Identifier", "Platform_Date", "Evidence_File_Name"),
    "Suspects": ("Suspect_Name", "Document_Type", "Country_Code", "ID_Number"),
}
DISCARD = {"Card_Holder_Mobile", "Card_Holder_Email", "Victim_Wallet_Name", "Evidence_File_Name"}
MAX_CHILD_ROWS = 50  # per complaint and sheet

# Identifiers the victim typed into a structured field, and the role that follows from the field (code sets it,
# never the model). The payment table is "Victim Account Details": the account the money left from (owner, 14 Dec);
# those values are the victim's own and never reach the model (hashed, and replaced in the narrative).
SUSPECT_DOC_ROLE = {
    "Mobile Number": "scam_contact", "WhatsApp Call": "scam_contact", "International Call": "scam_contact",
    "Landline Call": "scam_contact", "Email": "scam_contact", "Social Media Profile URL": "scam_contact",
    "URL": "scam_site", "Bank Account Number": "payment_destination",
}
PLATFORM_ROLE = {p: "scam_contact" for p in ("Email", "Facebook", "Instagram", "LinkedIn", "Snapchat", "Telegram",
                                              "Twitter", "WhatsApp", "Youtube")} | {"Website Url": "scam_site"}

# sighting.source_field (^[a-z_]{2,40}$) for identifiers from child rows -> the portal field, as shown to the model.
def suspect_source(document_type: str) -> str:
    return "suspect_doc_" + document_type.lower().replace(".", "").replace(" ", "_")


def platform_source(platform: str) -> str:
    return "platform_" + platform.lower().replace(" ", "_")


SOURCE_LABEL: dict[str, str] = {
    **{suspect_source(d): f"Suspect: {d}" for d in DOCUMENT_TYPES},
    **{platform_source(p): f"Where it happened: {p}" for p in PLATFORMS},
    "crypto_receiver": "Crypto: Receiver Wallet Address",
    # the old one-row columns (migration 0004) are suspect details too
    "suspect_mobile": "Suspect: Mobile Number", "suspect_email": "Suspect: Email",
    "suspect_website_url": "Suspect: URL", "suspect_social_handle": "Suspect: Social Media Profile URL",
    "suspect_bank_account": "Suspect: Bank Account Number", "suspect_ifsc": "Suspect: IFSC",
    "suspect_upi_id": "Suspect: UPI ID", "suspect_wallet_id": "Suspect: Wallet ID",
}
FIELD_ROLES: dict[str, str] = {
    **{f"Suspect: {d}": r for d, r in SUSPECT_DOC_ROLE.items()},
    **{f"Where it happened: {p}": r for p, r in PLATFORM_ROLE.items()},
    "Suspect: IFSC": "payment_destination", "Suspect: UPI ID": "payment_destination",
    "Suspect: Wallet ID": "payment_destination",
    "Crypto: Receiver Wallet Address": "payment_destination",
    "Crypto: Sender Wallet Address": "victim_own",
    **{f"Payments: {f}": "victim_own" for f in ("Account No", "Wallet ID", "VPA / UPI ID")},
}
