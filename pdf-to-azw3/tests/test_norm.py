from booklib import classify, is_label, norm, split_label


def test_ellipsis_variants_match():
    assert norm('Waiting . . . and Waiting') == norm('Waiting … and Waiting') == norm('Waiting...and waiting')


def test_quotes_and_dashes():
    assert norm('“Not Yet,” She Said') == norm('"Not Yet," she said')
    assert norm('The clerk’s question') == norm("The clerk's question")
    assert norm('Salt—and Iron') == norm('Salt – and Iron') == norm('Salt-and Iron')


def test_whitespace_and_case():
    assert norm('  CHAPTER\u00a01:\nThe  Salt Road ') == norm('Chapter 1: the salt road')


def test_trailing_footnote_markers():
    assert norm('The Long Harbour3') == norm('The Long Harbour')
    assert norm('The Long Harbour¹²') == norm('The Long Harbour')
    assert norm('“Not Yet,” She Said12') == norm('“Not Yet,” She Said')
    # a number that is part of the label stays
    assert norm('CHAPTER 12') != norm('CHAPTER')


def test_short_and_long_labels():
    assert norm('Ash') == 'ash'
    assert norm('X') == 'x'
    long = 'What the Surveyor Wrote ' * 10
    assert len(long) > 200 and norm(long) == norm(long.upper())


def test_split_label():
    assert split_label('CHAPTER 4: The Title') == ('CHAPTER 4', 'The Title')
    assert split_label('Chapter Four — The Title') == ('Chapter Four', 'The Title')
    assert split_label('IV. The Title') == ('IV', 'The Title')
    assert split_label('Part One The Storm') == ('Part One', 'The Storm')
    assert split_label('CHAPTER 4') == ('CHAPTER 4', None)
    assert split_label('Prologue') == ('Prologue', None)
    assert split_label('The Long Harbour') == (None, 'The Long Harbour')
    assert split_label('Introduction to Birds') == (None, 'Introduction to Birds')
    assert split_label('Chapter Twenty-One: Late') == ('Chapter Twenty-One', 'Late')


def test_labels():
    for t in ['CHAPTER 1', 'Chapter One', 'chapter xiv', 'PART TWO', 'Book III', 'Section 4', 'Prologue',
              'EPILOGUE', 'Introduction', 'Preface', 'Foreword', 'Afterword', 'Conclusion', 'Appendix B',
              'Index', 'Acknowledgments', 'About the Author', 'Also by Jane Doe', 'Selected Bibliography']:
        assert is_label(t), t
    for t in ['The Long Harbour', 'Chapters of my life were long', 'Notes from a Small Island']:
        assert not is_label(t), t
    assert is_label('7', allow_bare_number=True) and not is_label('7')


def test_classify():
    assert classify('CONTENTS') == 'front'
    assert classify('Foreword') == 'front'
    assert classify('Chapter One: The Mapmaker') == 'main'
    assert classify('Introduction') == 'main'
    assert classify('Epilogue') == 'main'
    assert classify('The Long Harbour') == 'main'
    for t in ['Notes', 'Bibliography', 'Index', 'Appendix A', 'Appendix A: Tables', 'About the Author',
              'Also by R. Q. Fixture', 'Glossary', 'Acknowledgements', 'Endnotes', 'References']:
        assert classify(t) == 'back', t
    assert classify('Notes from a Small Island') == 'main'


def test_label_key_ignores_number_style():
    from booklib import label_key
    assert label_key('STAVE I') == label_key('Stave One.') == label_key('stave 1') == 'stave#1'
    assert label_key('Chapter Twenty-One: Late') == label_key('CHAPTER XXI: Late') == label_key('Chapter 21 — Late')
    assert label_key('Chapter 2') != label_key('Part 2')
    assert label_key('The Title') == ''
