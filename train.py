"""Train an Elo estimator on a PGN corpus containing WhiteElo/BlackElo headers."""
import argparse
import pickle
from contextlib import contextmanager
import io
from pathlib import Path
import chess
import chess.pgn
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupShuffleSplit
from features import FEATURE_NAMES, extract_features


@contextmanager
def open_games(path):
    """Stream plain PGN or .pgn.zst without decompressing an archive to disk."""
    path = Path(path)
    if path.name.endswith(".zst"):
        import zstandard as zstd
        with path.open("rb") as f:
            with zstd.ZstdDecompressor().stream_reader(f) as binary:
                with io.TextIOWrapper(binary, encoding="utf-8-sig", errors="replace") as stream:
                    yield stream
    else:
        with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            yield stream


def collect(path, limit, min_moves, max_moves, min_elo, max_elo, time_control):
    rows, targets, groups = [], [], []
    read = usable = 0
    with open_games(path) as stream:
        while read < limit:
            game = chess.pgn.read_game(stream)
            if game is None: break
            read += 1
            if game.errors: continue
            if game.headers.get('Variant','Standard') != 'Standard': continue
            if time_control and game.headers.get('TimeControl') != time_control: continue
            try:
                ratings = [int(game.headers[f'{side}Elo']) for side in ('White','Black')]
            except (KeyError, ValueError):
                continue
            if not all(min_elo <= r <= max_elo for r in ratings): continue
            if sum(1 for _ in game.mainline_moves()) < min_moves*2: continue
            group_id = read
            # Sample prefixes instead of only complete games. Training on the
            # 12th, 16th, ... 30th move matches use in live analysis.
            checkpoints = sorted(set([*range(min_moves, max_moves + 1, 4), max_moves]))
            for color, rating in zip((chess.WHITE, chess.BLACK), ratings):
                for n in checkpoints:
                    row = extract_features(game, color, max_own_moves=n)
                    if row is not None and row[0] >= n:
                        rows.append(row); targets.append(rating); groups.append(group_id)
            usable += 1
            if read % 5000 == 0: print(f'Read {read:,} games; usable {usable:,}',flush=True)
    return np.array(rows), np.array(targets), np.array(groups), read, usable


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--pgn',required=True,help='Uncompressed PGN of rated games')
    parser.add_argument('--limit',type=int,default=50000)
    parser.add_argument('--min-moves',type=int,default=12)
    parser.add_argument('--max-moves',type=int,default=30)
    parser.add_argument('--min-elo',type=int,default=600)
    parser.add_argument('--max-elo',type=int,default=2600)
    parser.add_argument('--time-control',default='',help='Optional exact PGN TimeControl header')
    parser.add_argument('--model',default=str(Path(__file__).resolve().parent / 'models' / 'elo_model.pkl'))
    args=parser.parse_args()
    if args.min_moves < 1 or args.max_moves < args.min_moves:
        parser.error("Require 1 <= --min-moves <= --max-moves")
    X,y,groups,read,usable=collect(args.pgn,args.limit,args.min_moves,args.max_moves,args.min_elo,args.max_elo,args.time_control)
    if len(X)<50: raise SystemExit(f'Only {len(X)} samples; provide more rated games (at least 50 samples needed).')
    train_idx,test_idx=next(GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42).split(X,y,groups))
    model=HistGradientBoostingRegressor(max_iter=150,max_leaf_nodes=15,l2_regularization=20,random_state=42)
    model.fit(X[train_idx],y[train_idx])
    predictions=model.predict(X[test_idx])
    mae=float(mean_absolute_error(y[test_idx],predictions))
    naive=float(mean_absolute_error(y[test_idx],np.full(len(test_idx),np.mean(y[train_idx]))))
    print(f'PGN games read: {read:,}; usable: {usable:,}; samples: {len(X):,}')
    print(f'Test MAE: {mae:.1f} Elo; constant baseline MAE: {naive:.1f} Elo')
    print('The held-out split separates games, NOT players; results may be optimistic.')
    if mae >= naive:
        print('WARNING: This baseline did not beat the simple mean-Elo predictor.')
    print('Note: MAE is from a game-disjoint split, not a player-disjoint split.')
    dest=Path(args.model); dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open('wb') as f:
        pickle.dump({'model':model,'features':FEATURE_NAMES,'min_moves':args.min_moves,'max_moves':args.max_moves,
            'rating_bounds':[args.min_elo,args.max_elo],'test_mae':mae,'baseline_mae':naive,
            'game_count':usable,'time_control':args.time_control},f)
    print(f'Saved to {dest}')

if __name__=='__main__': main()
