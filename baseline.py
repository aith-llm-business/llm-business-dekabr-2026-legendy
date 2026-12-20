import re


def extract_order(text):
    text = text.casefold().replace("ё", "е")
    if re.search(r"оператор|человек|менеджер|отмен[иья]|возврат|верни|измен|поменя|удал|перенес", text):
        return None
    if not re.search(r"\b(статус\w*|где|что с|как там|отправили|доставили|когда придет)\b", text):
        return None
    # В учебном наборе номера четырёхзначные. Два разных номера неоднозначны.
    numbers = set(re.findall(r"\b[0-9]{4}\b", text))
    if len(numbers) != 1:
        return None
    match = re.search(r"(?:\bзаказ(?:а|у|ом|е)?\s*(?:номер|№|#)?|№|#)\s*([0-9]{4})\b", text)
    return int(match[1]) if match else None
