"""Command-line entry point for the local AgroYield demonstration."""

import argparse

from .server import serve


def main() -> None:
    parser = argparse.ArgumentParser(description="Ejecuta AgroYield Simulator localmente.")
    parser.add_argument("--host", default="127.0.0.1", help="Interfaz de escucha (por defecto, solo localhost).")
    parser.add_argument("--port", type=int, default=8765, help="Puerto HTTP (por defecto: 8765).")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port debe estar entre 1 y 65535")
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("Aviso: este servidor local no tiene autenticación; no lo expongas a redes públicas.")
    serve(args.host, args.port)


if __name__ == "__main__":
    main()