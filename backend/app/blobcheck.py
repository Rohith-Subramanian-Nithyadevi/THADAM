"""Check the evidence file store against the database (F04).

    docker compose exec api python -m app.blobcheck          # re-hash a 5% sample
    docker compose exec api python -m app.blobcheck --full   # re-hash every file

Exit code 0 = no problem found; 1 = problems listed. Writes one blob.check audit event.
"""

from app.blobstore import main

if __name__ == "__main__":
    main()
