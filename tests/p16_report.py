"""Validate both P16 series independently. Only the anchored series estimates Elo."""
import argparse
import json
from pathlib import Path
import chess
import chess.pgn

from p14_benchmark import digest
from p14_report import audit, require
from p15_colors import analyze


def report(root, model, duel):
    ref = "00628bd9c9855c1b7ff93d7f8d51b413586cdc6336fe637f9a14a61531a05aca"
    directories = [root / name for name in ("colab", "kaggle")]
    plan = [(4, 16000001), (8, 16000002)] if duel else [(32, 14000001), (16, 14000002)]
    for folder, (count, seed) in zip(directories, plan):
        cfg = json.loads((folder / "settings.json").read_bytes())
        require((cfg["pairs"], cfg["seed"]) == (count, seed), "wrong opening set")
        require(cfg["reference"] == ref and cfg["arbiter"] == "1.11.2", "wrong reference")
        require(cfg["depth"] == 5 and cfg["elo"] == (None if duel else 1320), "wrong strength")
    result = audit(directories, model)
    result["colors"] = analyze(root, model, verified=result)
    return result


def export_pgn(root, path, duel):
    opponent = "Stockfish 16 D5" if duel else "Stockfish 16 D5 UCI_Elo 1320"
    with path.open("w", encoding="utf8") as stream:
        for site in ("colab", "kaggle"):
            folder = root / site
            for file in sorted(folder.glob("*-*.json")):
                row = json.loads(file.read_bytes())
                players = ["Bilge P15 D5", opponent]
                if not row["white"]:
                    players.reverse()
                game = chess.pgn.Game()
                game.headers.update(Event="Bilge P16", Site=site, Round=str(row["pair"]+1),
                                    White=players[0], Black=players[1], Result=row["result"])
                board = chess.Board()
                node = game
                for uci in row["moves"]:
                    node = node.add_variation(board.push_uci(uci))
                print(game, file=stream, end="\n\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--duel", action="store_true")
    parser.add_argument("--pgn", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.root, digest(args.model), args.duel), indent=2))
    if args.pgn:
        export_pgn(args.root, args.pgn, args.duel)
