# Typed C loop over the string: no intermediate list like str.split() builds.
def word_count(str text) -> int:
    cdef Py_ssize_t words = 0
    cdef bint in_word = False
    cdef Py_UCS4 ch
    for ch in text:
        if ch.isspace():
            in_word = False
        elif not in_word:
            in_word = True
            words += 1
    return words
