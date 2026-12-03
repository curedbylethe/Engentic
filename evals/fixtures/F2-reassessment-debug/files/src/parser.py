from src.normalizer import normalize
def parse_line(line: str) -> list[str]:
    return normalize(line.split(','))
