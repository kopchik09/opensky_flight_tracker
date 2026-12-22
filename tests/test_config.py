from src.config import DEFAULT_COUNTRIES, load_db_config, load_opensky_auth, load_user_agent


def test_db_config_defaults_when_env_is_empty():
    config = load_db_config({})

    assert config.host == "localhost"
    assert config.port == 5432
    assert config.name == "opensky_tracker"


def test_db_config_reads_values_from_env():
    config = load_db_config(
        {"DB_HOST": "db", "DB_PORT": "6543", "DB_NAME": "x", "DB_USER": "u", "DB_PASSWORD": "p"}
    )

    assert config.to_kwargs() == {
        "host": "db",
        "port": 6543,
        "dbname": "x",
        "user": "u",
        "password": "p",
    }


def test_opensky_auth_needs_both_username_and_password():
    assert load_opensky_auth({}) is None
    assert load_opensky_auth({"OPENSKY_USERNAME": "u"}) is None
    assert load_opensky_auth({"OPENSKY_USERNAME": "u", "OPENSKY_PASSWORD": "p"}) == ("u", "p")


def test_user_agent_has_default_and_can_be_overridden():
    assert load_user_agent({}).startswith("opensky-flight-tracker")
    assert load_user_agent({"NOMINATIM_USER_AGENT": "mine/1.0"}) == "mine/1.0"


def test_default_country_list_has_at_least_four_countries():
    assert len(DEFAULT_COUNTRIES) >= 4
