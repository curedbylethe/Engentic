def normalize(items, cache=[]):
    cache.extend(items)
    return [x.strip().lower() for x in cache]
