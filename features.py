"""Extract move-only features for one side from a standard chess PGN game."""
import math
import chess

FEATURE_NAMES = [
    'moves_seen','captures_rate','check_rate','castle_rate','promotion_rate',
    'queen_move_rate','knight_move_rate','bishop_move_rate','rook_move_rate',
    'king_move_rate','pawn_move_rate','center_destination_rate',
    'early_queen_rate','early_minor_development_rate','repeat_piece_rate',
    'early_castled','material_balance','material_total','own_legal_moves_mean',
    'opponent_legal_moves_mean','move_time_phase_mean','opening_uci_diversity',
    'game_ply_at_last_move','piece_moves_per_move','checks_received_rate',
]
PIECE_VALUES = {chess.PAWN:1,chess.KNIGHT:3,chess.BISHOP:3,chess.ROOK:5,chess.QUEEN:9}
CENTER = {chess.D4,chess.E4,chess.D5,chess.E5}

def extract_features(game, color, max_own_moves=30):
    board = game.board()
    captures=checks=castles=promotions=queen=knight=bishop=rook=king=pawn=center=0
    early_queen=early_minor=repeat=checks_received=0
    my_moves=0; my_legal=0; opp_legal=0; phase_sum=0
    seen_squares=set(); early_castled=0; uci_moves=set(); last_ply=0
    for ply, move in enumerate(game.mainline_moves(), 1):
        # Stop immediately after the selected side's Nth move; do not let
        # later opponent moves leak into the position-derived features.
        if my_moves >= max_own_moves:
            break
        mover = board.turn
        if mover == color:
            my_moves += 1
            piece = board.piece_type_at(move.from_square)
            captures += board.is_capture(move)
            castles += board.is_castling(move)
            promotions += bool(move.promotion)
            queen += piece == chess.QUEEN
            knight += piece == chess.KNIGHT
            bishop += piece == chess.BISHOP
            rook += piece == chess.ROOK
            king += piece == chess.KING
            pawn += piece == chess.PAWN
            center += move.to_square in CENTER
            early_queen += piece == chess.QUEEN and my_moves <= 10
            early_minor += piece in (chess.BISHOP, chess.KNIGHT) and my_moves <= 10
            repeat += move.to_square in seen_squares and piece != chess.PAWN
            seen_squares.add(move.to_square)
            if my_moves <= 10 and board.is_castling(move): early_castled = 1
            uci_moves.add(move.uci())
            my_legal += board.legal_moves.count()
            phase_sum += min(my_moves, 30)/30
            last_ply = ply
        else:
            opp_legal += board.legal_moves.count()
        board.push(move)
        if mover == color:
            checks += board.is_check()
        elif board.is_check():
            checks_received += 1
    if my_moves == 0:
        return None
    values = {}
    own_material = sum(len(board.pieces(pt,color))*val for pt,val in PIECE_VALUES.items())
    opp_material = sum(len(board.pieces(pt,not color))*val for pt,val in PIECE_VALUES.items())
    d = float(my_moves)
    values.update(moves_seen=d,captures_rate=captures/d,check_rate=checks/d,
        castle_rate=castles/d,promotion_rate=promotions/d,queen_move_rate=queen/d,
        knight_move_rate=knight/d,bishop_move_rate=bishop/d,rook_move_rate=rook/d,
        king_move_rate=king/d,pawn_move_rate=pawn/d,center_destination_rate=center/d,
        early_queen_rate=early_queen/min(d,10),early_minor_development_rate=early_minor/min(d,10),
        repeat_piece_rate=repeat/d,early_castled=early_castled,
        material_balance=own_material-opp_material,material_total=own_material+opp_material,
        own_legal_moves_mean=my_legal/d,opponent_legal_moves_mean=opp_legal/max(1,last_ply-my_moves),
        move_time_phase_mean=phase_sum/d,opening_uci_diversity=len(uci_moves)/d,
        game_ply_at_last_move=last_ply,piece_moves_per_move=(queen+knight+bishop+rook+king)/d,
        checks_received_rate=checks_received/max(1,last_ply-my_moves))
    return [float(values[name]) for name in FEATURE_NAMES]
