"""Seed only fictional title pointers and synthetic evaluator calibrations."""
def seed(conn):
    conn.execute("INSERT INTO fictional_pieces VALUES ('PIECE-HARBOR','纸港夜灯原作练习段') ON CONFLICT DO NOTHING")
    conn.execute(
        "INSERT INTO score_editions VALUES ('ED-SHORT','PIECE-HARBOR','REF-SHORT',ARRAY['melody','inner','bass']),"
        "('ED-ROOM','PIECE-HARBOR','REF-ROOM',ARRAY['melody','inner','bass']) ON CONFLICT DO NOTHING"
    )
    # 两个版本各登记旋律/中声/低声三本分谱册，供同晚多场配谱演示互斥借用
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO part_copies(edition_code,voice,copy_ref) VALUES (%s,%s,%s) "
            "ON CONFLICT (edition_code,voice) DO NOTHING",
            [(edition, voice, f"COPY-{edition}-{voice}-0001")
             for edition in ("ED-SHORT", "ED-ROOM") for voice in ("melody", "inner", "bass")],
        )
    expected = ["REF-A", "REF-B", "REF-C", "REF-D"]
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO evaluator_anchors VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                           [("CAL-ONE", "EVAL-ALPHA", expected, expected),
                            ("CAL-TWO", "EVAL-BETA", expected, list(reversed(expected))),
                            ("CAL-THREE", "EVAL-GAMMA", expected, ["REF-A", "REF-C", "REF-B", "REF-D"])])
