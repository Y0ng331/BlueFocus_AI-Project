import logging
from token import OP
logger = logging.getLogger("avp_agent_service")
logger.info("Get Capital Tool module loaded...")


OP_QUERY = "query"
OP_UPDATE = "update"
OP_CREATE = "create"
OP_DELETE = "delete"

# --- 3. Define the Tool (Only for the first agent) ---
def get_capital_city(country: str) -> str:
    """Retrieves the capital city of a given country."""
    logger.info(f"Tool Call: get_capital_city(country='{country}')")
    country_capitals = {
        "united states": "Washington, D.C.",
        "canada": "Ottawa",
        "france": "Paris",
        "japan": "Tokyo",
    }
    result = country_capitals.get(country.lower(), f"Sorry, I couldn't find the capital for {country}.")
    logger.info(f"Tool Result: '{result}'")
    return result