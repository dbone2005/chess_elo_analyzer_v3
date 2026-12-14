"""Predict rating for one side of each PGN game."""
import argparse
import pickle
from pathlib import Path
import chess
import chess.pgn
from features import FEATURE_NAMES, extract_features

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--pgn',required=True)
    p.add_argument('--model',default='models/elo_model.pkl')
    p.add_argument('--side',choices=['white','black','both'],default='both')
    p.add_argument('--every',type=int,default=5,help='Progressively predict every N own moves')
    args=p.parse_args()
    with open(args.model,'rb') as f: artifact=pickle.load(f)
    if artifact['features'] != FEATURE_NAMES: raise SystemExit('Model feature schema mismatch')
    with open(args.pgn,encoding='utf-8-sig') as f:
        game_idx=0
        while (game:=chess.pgn.read_game(f)) is not None:
            game_idx+=1
            if game.errors:
                print(f'Game {game_idx}: PGN parse errors; skipped')
                continue
            print(f'\nGame {game_idx}: {game.headers.get("White","White")} vs {game.headers.get("Black","Black")}')
            for color,label in ((chess.WHITE,'White'),(chess.BLACK,'Black')):
                if args.side not in ('both',label.lower()): continue
                for n in range(artifact['min_moves'],artifact['max_moves']+1,args.every):
                    x=extract_features(game,color,max_own_moves=n)
                    if x is None or x[0]<n: break
                    elo=float(artifact['model'].predict([x])[0])
                    lo,hi=artifact['rating_bounds']
                    elo=max(lo,min(hi,elo))
                    print(f'  {label:5s} after {n:2d} moves: estimated {elo:.0f} Elo')
                # Always show final bounded observation, including short games when possible.
                x=extract_features(game,color,max_own_moves=artifact['max_moves'])
                if x is not None and x[0] >= artifact['min_moves']:
                    print(f'  {label:5s} final ({int(x[0])} sampled moves): {float(artifact["model"].predict([x])[0]):.0f} Elo')
                else:
                    print(f'  {label:5s}: too few moves for this model')
    if game_idx==0: print('No games found in the PGN')

if __name__=='__main__': main()
