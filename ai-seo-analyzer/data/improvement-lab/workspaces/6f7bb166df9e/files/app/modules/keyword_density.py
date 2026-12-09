def keyword_density(text, kw):
    words = text.lower().split()
    return words.count(kw.lower()) / max(len(words), 1)
