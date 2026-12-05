CREATE TABLE fictional_pieces(code text PRIMARY KEY,title text NOT NULL);
CREATE TABLE score_editions(code text PRIMARY KEY,piece_code text NOT NULL REFERENCES fictional_pieces(code),
    notation_ref text NOT NULL UNIQUE,covered_voices text[] NOT NULL CHECK(cardinality(covered_voices)>0));
CREATE TABLE edition_authorizations(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    edition_code text NOT NULL REFERENCES score_editions(code),permission_ref text NOT NULL UNIQUE,approved boolean NOT NULL,
    valid_from timestamptz NOT NULL,valid_until timestamptz NOT NULL CHECK(valid_until>valid_from),
    registered_by text NOT NULL REFERENCES users(username));
CREATE TABLE rehearsals(code text PRIMARY KEY,piece_code text NOT NULL REFERENCES fictional_pieces(code),
    scheduled_at timestamptz NOT NULL,required_voices text[] NOT NULL CHECK(cardinality(required_voices)>0),
    ballot_revision integer NOT NULL DEFAULT 0);
CREATE TABLE rehearsal_candidates(rehearsal_code text REFERENCES rehearsals(code),edition_code text REFERENCES score_editions(code),
    PRIMARY KEY(rehearsal_code,edition_code));
