from alembic import context

from app.config import get_settings
from app.db import make_engine
from app.models import Base, UTCDateTime


def render_item(type_, obj, autogen_context):
    # Migrations must keep working when the application code changes, so they never import it.
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime()"
    return False


def include_name(name, type_, parent_names):
    # The keyword index and its internal tables are written by hand in the migrations.
    return type_ != "table" or not name.startswith("chunk_search")


def run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
        render_item=render_item,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


# The app passes its own connection. The alembic command line does not.
if (shared := context.config.attributes.get("connection")) is not None:
    run(shared)
else:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    with make_engine(settings.database_url).connect() as own:
        run(own)
