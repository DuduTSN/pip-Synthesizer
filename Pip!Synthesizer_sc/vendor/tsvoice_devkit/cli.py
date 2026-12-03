#!/usr/bin/env python3
"""
TSVoiceDevKit - Command line interface

Usage examples:
  tsvoice info model.tsvoice
  tsvoice decrypt model.tsvoice
  tsvoice encrypt model.htsvoice
  tsvoice extract model.tsvoice --out-dir ./extracted
  tsvoice set-comment model.tsvoice "My custom bank" -o new.tsvoice
  tsvoice clone model.tsvoice --comment "Finetuned v1" -o mybank.tsvoice
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .convert import htsvoice_to_tsvoice, tsvoice_to_htsvoice
from .voice import TSVoice
from . import chrvoice as chr


def cmd_info(args: argparse.Namespace) -> int:
    voice = TSVoice.load(args.input)
    print(voice.info())
    return 0


def cmd_decrypt(args: argparse.Namespace) -> int:
    dst = tsvoice_to_htsvoice(args.input, args.output)
    print(f"Decrypted → {dst}")
    return 0


def cmd_encrypt(args: argparse.Namespace) -> int:
    dst = htsvoice_to_tsvoice(args.input, args.output)
    print(f"Encrypted → {dst}")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    voice = TSVoice.load(args.input)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Write header
    header_path = out_dir / "header.txt"
    header_path.write_text(voice.header_bytes.decode("utf-8", errors="replace"), encoding="utf-8")
    print(f"Wrote {header_path}")

    # Write each stream
    for name, data in voice.streams.items():
        safe_name = name.replace("[", "_").replace("]", "_").replace("/", "_")
        p = out_dir / f"{safe_name}.bin"
        p.write_bytes(data)
        print(f"Wrote {p} ({len(data):,} bytes)")

    # Write a small manifest
    manifest = {
        "source": str(voice.source_path),
        "encrypted_source": voice.is_encrypted_source,
        "global": voice.header.global_params,
        "streams": list(voice.streams.keys()),
        "section_sizes": voice.header.section_sizes,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"Wrote {out_dir / 'manifest.json'}")
    return 0


def cmd_set_comment(args: argparse.Namespace) -> int:
    voice = TSVoice.load(args.input)
    voice.set_comment(args.comment)
    out = Path(args.output) if args.output else Path(args.input)
    if out.suffix.lower() == ".tsvoice" or voice.is_encrypted_source:
        voice.save_tsvoice(out)
    else:
        voice.save_htsvoice(out)
    print(f"Updated comment → {out}")
    return 0


def cmd_clone(args: argparse.Namespace) -> int:
    voice = TSVoice.load(args.input)
    clone = voice.clone()
    if args.comment:
        clone.set_comment(args.comment)
    out = Path(args.output)
    if out.suffix.lower() == ".htsvoice":
        clone.save_htsvoice(out)
    else:
        clone.save_tsvoice(out)
    print(f"Cloned voice bank → {out}")
    print(clone.info())
    return 0


def cmd_pack_chrvoice(args: argparse.Namespace) -> int:
    meta = {}
    if args.name:
        meta["name"] = args.name
    if args.author:
        meta["author"] = args.author
    if args.description:
        meta["description"] = args.description
    out = chr.pack_folder(args.folder, args.output, password=args.password, meta=meta or None)
    print(f"Empacotado → {out}")
    print(chr.read_header(out))
    return 0


def cmd_unpack_chrvoice(args: argparse.Namespace) -> int:
    files = chr.unpack_chrvoice(args.input, password=args.password)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        p = out_dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        print(f"  {name} ({len(data):,} bytes)")
    print(f"Desembrulhado → {out_dir} ({len(files)} ficheiros)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tsvoice",
        description="TSVoiceDevKit – create, inspect and convert HTS/TSVoice voice banks",
    )
    parser.add_argument("--version", action="version", version=f"TSVoiceDevKit {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # info
    p = sub.add_parser("info", help="Show header and structure of a voice bank")
    p.add_argument("input", help=".tsvoice or .htsvoice file")
    p.set_defaults(func=cmd_info)

    # decrypt
    p = sub.add_parser("decrypt", help="Convert .tsvoice → .htsvoice")
    p.add_argument("input", help=".tsvoice file")
    p.add_argument("-o", "--output", help="Output .htsvoice path")
    p.set_defaults(func=cmd_decrypt)

    # encrypt
    p = sub.add_parser("encrypt", help="Convert .htsvoice → .tsvoice")
    p.add_argument("input", help=".htsvoice file")
    p.add_argument("-o", "--output", help="Output .tsvoice path")
    p.set_defaults(func=cmd_encrypt)

    # extract
    p = sub.add_parser("extract", help="Extract header + binary streams to a folder")
    p.add_argument("input", help=".tsvoice or .htsvoice file")
    p.add_argument("--out-dir", required=True, help="Directory to write extracted files")
    p.set_defaults(func=cmd_extract)

    # set-comment
    p = sub.add_parser("set-comment", help="Change the COMMENT field")
    p.add_argument("input", help="Voice file")
    p.add_argument("comment", help="New comment string")
    p.add_argument("-o", "--output", help="Output path (default: overwrite)")
    p.set_defaults(func=cmd_set_comment)

    # clone
    p = sub.add_parser("clone", help="Clone a voice bank (starting point for a new bank)")
    p.add_argument("input", help="Source voice")
    p.add_argument("-o", "--output", required=True, help="Destination .tsvoice or .htsvoice")
    p.add_argument("--comment", help="New COMMENT for the clone")
    p.set_defaults(func=cmd_clone)

    # pack-chrvoice
    p = sub.add_parser("pack-chrvoice", help="Empacotar pasta UTAU → .chrvoice (pip_synth)")
    p.add_argument("folder", help="Pasta do voicebank (wavs + config.ini)")
    p.add_argument("-o", "--output", required=True, help="Ficheiro .chrvoice de saída")
    p.add_argument("--password", help="Palavra-passe opcional")
    p.add_argument("--name", help="Nome do cantor")
    p.add_argument("--author", help="Autor")
    p.add_argument("--description", help="Descrição")
    p.set_defaults(func=cmd_pack_chrvoice)

    # unpack-chrvoice
    p = sub.add_parser("unpack-chrvoice", help="Desembrulhar .chrvoice → pasta")
    p.add_argument("input", help="Ficheiro .chrvoice")
    p.add_argument("--out-dir", required=True, help="Pasta de destino")
    p.add_argument("--password", help="Palavra-passe se protegido")
    p.set_defaults(func=cmd_unpack_chrvoice)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())