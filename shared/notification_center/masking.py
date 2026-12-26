def mask_phone(phone_number: str) -> str:
    phone = "".join(ch for ch in (phone_number or "") if ch.isdigit())
    if not phone:
        return ""
    if "*" in phone_number and len(phone) == 7:
        return f"{phone[:3]}****{phone[-4:]}"
    if len(phone) <= 7:
        return "***"
    return f"{phone[:3]}****{phone[-4:]}"


def mask_email(email: str) -> str:
    value = (email or "").strip()
    if not value:
        return ""
    if "@" not in value:
        return "***"
    local, _, domain = value.partition("@")
    if len(local) <= 1:
        return f"*@{domain}"
    if len(local) <= 4:
        return f"{local[0]}***@{domain}"
    return f"{local[:3]}***@{domain}"
