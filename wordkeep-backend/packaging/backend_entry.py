"""PyInstaller entry point for the HTTP worker."""

from multiprocessing import freeze_support

if __name__ == "__main__":
    freeze_support()

    from wordkeep_backend.interfaces.http import main

    main()
