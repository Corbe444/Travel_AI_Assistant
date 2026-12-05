r"""Sync the local activity index. Run from backend: python -m scripts.seed_vector_database.

First use: add --download-model to authorize downloading the public CPU model.
PostgreSQL is accessed inside a read-only transaction; only Chroma is modified.
"""

import argparse
import logging
from time import perf_counter


def activity_documents(session):
    from sqlalchemy import select

    from app.models import Activity, City, Country
    from app.rag.vector_store import ActivityDocument

    rows = session.execute(select(Activity, City, Country).join(City, Activity.city_id == City.id)
                           .join(Country, City.country_id == Country.id).order_by(Activity.id))
    return [ActivityDocument(activity.id, city.id, country.iso_code, activity.category,
        f"Nome: {activity.name}\nDescrizione: {activity.description}\nCategoria: {activity.category}\n"
        f"Pubblico: {activity.target_audience}\nCitta: {city.name}\nNazione: {country.name}")
        for activity, city, country in rows]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sincronizza le attivita PostgreSQL in Chroma locale.")
    parser.add_argument("--download-model", action="store_true", help="Consenti il download iniziale del modello pubblico.")
    args = parser.parse_args(argv)
    previous_logging = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        from sqlalchemy import text

        from app.config import settings
        from app.database import SessionLocal
        from app.rag.factory import vector_store

        started = perf_counter()
        with SessionLocal() as session:
            try:
                session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                documents = activity_documents(session)
            finally:
                session.rollback()
        stats = vector_store(settings, allow_download=args.download_model).synchronize(documents)
        print(f"Indice sincronizzato: {stats['total']} attivita, {stats['updated']} aggiornate, "
              f"{stats['deleted']} rimosse; embedding 384D/coseno/CPU; {perf_counter() - started:.2f}s.")
        return 0
    except Exception:
        print("Indicizzazione non riuscita. Verifica PostgreSQL, modello locale e compatibilita dell'indice.")
        return 1
    finally:
        logging.disable(previous_logging)


if __name__ == "__main__":
    raise SystemExit(main())
