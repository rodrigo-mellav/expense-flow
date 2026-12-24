import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

import joblib
from django.conf import settings
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from ..models import Expense


MIN_TRAINING_SAMPLES = 10
MIN_SAMPLES_PER_CATEGORY = 2
MIN_MODEL_CONFIDENCE = 0.55
RULE_CONFIDENCE = 0.7

RULE_KEYWORDS = {
    Expense.CATEGORY_FOOD: (
        "pan", "fideos", "pasta", "arroz", "fruta", "frutas", "verdura",
        "verduras", "carne", "pollo", "huevos", "leche", "queso", "palta",
        "paltas", "feria", "almacen", "colacion",
        "supermercado", "super", "mercado", "lider", "jumbo", "unimarc",
        "almuerzo", "cena", "desayuno", "comida", "restaurante", "delivery",
        "pizza", "sushi", "panaderia", "cafe", "once", "verduleria",
        "carniceria",
    ),
    Expense.CATEGORY_TRANSPORT: (
        "bip", "tarjeta bip", "metro", "red", "micro", "pasaje", "bencina",
        "parquimetro", "peaje", "uber", "cabify", "didi", "taxi", "autobus",
        "bus", "colectivo", "combustible", "gasolina", "estacionamiento",
        "transporte", "tren",
    ),
    Expense.CATEGORY_GAMES: (
        "steam", "eneba", "instant gaming", "psn", "nintendo", "xbox",
        "game pass", "videojuego", "videojuegos", "juego", "juegos",
        "gaming", "playstation", "roblox", "fortnite", "minecraft",
    ),
    Expense.CATEGORY_SUBSCRIPTIONS: (
        "spotify", "netflix", "disney", "hbo", "max", "youtube", "icloud",
        "google one", "prime", "suscripcion", "mensualidad",
    ),
    Expense.CATEGORY_EDUCATION: (
        "curso", "libro", "udemy", "certificacion", "matricula", "inacap",
        "aiep", "universidad", "colegio", "escuela", "educacion", "clase",
        "academia", "capacitacion", "diplomado",
    ),
    Expense.CATEGORY_ENTERTAINMENT: (
        "cine", "concierto", "entrada", "bar", "teatro", "fantasilandia",
        "museo", "evento", "festival", "discoteca",
    ),
    Expense.CATEGORY_OTHER: (
        "pago luz", "luz", "enel", "agua", "aguas andinas", "gas",
        "internet", "vtr", "entel", "movistar", "arriendo",
        "contribuciones",
    ),
}


def _normalize_text(text):
    normalized = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(
        character for character in normalized if not unicodedata.combining(character)
    )
    return " ".join(without_accents.split())


def _combined_text(title, description):
    return _normalize_text(
        " ".join(part for part in (title, description) if part and part.strip())
    )


def _suggest_with_rules(text):
    normalized_text = _normalize_text(text)
    for category, keywords in RULE_KEYWORDS.items():
        for keyword in keywords:
            if re.search(rf"\b{re.escape(keyword)}\b", normalized_text):
                return {
                    "category": category,
                    "confidence": RULE_CONFIDENCE,
                    "source": "rules",
                }
    return None


def _model_path(user_id):
    return Path(settings.BASE_DIR) / ".artifacts" / "category_models" / f"user_{user_id}.joblib"


def _get_user_model(user_id):
    valid_categories = {key for key, _ in Expense.CATEGORY_CHOICES}
    rows = list(
        Expense.objects.active().filter(user_id=user_id, category__in=valid_categories)
        .order_by("pk")
        .values_list("pk", "title", "description", "category")
    )
    training_rows = [
        (expense_id, _combined_text(title, description), category)
        for expense_id, title, description, category in rows
    ]
    training_rows = [row for row in training_rows if row[1]]
    if len(training_rows) < MIN_TRAINING_SAMPLES:
        return None

    category_counts = Counter(category for _, _, category in training_rows)
    trainable_categories = {
        category
        for category, count in category_counts.items()
        if count >= MIN_SAMPLES_PER_CATEGORY
    }
    if len(trainable_categories) < 2:
        return None

    signature_payload = json.dumps(training_rows, ensure_ascii=False, separators=(",", ":"))
    signature = hashlib.sha256(signature_payload.encode("utf-8")).hexdigest()
    path = _model_path(user_id)
    if path.exists():
        artifact = joblib.load(path)
        if artifact.get("signature") == signature:
            return artifact

    eligible_rows = [
        (text, category)
        for _, text, category in training_rows
        if category in trainable_categories
    ]
    if len(eligible_rows) < MIN_TRAINING_SAMPLES:
        return None

    texts, labels = zip(*eligible_rows)
    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        lowercase=False,
    )
    if not any(vectorizer.build_analyzer()(text) for text in texts):
        return None

    classifier = LogisticRegression(max_iter=1000, class_weight="balanced")
    classifier.fit(vectorizer.fit_transform(texts), labels)

    artifact = {
        "signature": signature,
        "vectorizer": vectorizer,
        "classifier": classifier,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, path)
    return artifact


def suggest_category(user, title, description=""):
    text = _combined_text(title, description)
    artifact = _get_user_model(user.pk)
    rule_suggestion = _suggest_with_rules(text)

    if artifact and text:
        vector = artifact["vectorizer"].transform([text])
        probabilities = artifact["classifier"].predict_proba(vector)[0]
        best_index = probabilities.argmax()
        confidence = float(probabilities[best_index])
        if confidence >= MIN_MODEL_CONFIDENCE:
            predicted_category = artifact["classifier"].classes_[best_index]
            if (
                predicted_category == Expense.CATEGORY_OTHER
                and rule_suggestion
                and rule_suggestion["category"] == Expense.CATEGORY_FOOD
            ):
                return rule_suggestion
            return {
                "category": predicted_category,
                "confidence": round(confidence, 4),
                "source": "model",
            }

    if rule_suggestion:
        return rule_suggestion

    return {
        "category": Expense.CATEGORY_OTHER,
        "confidence": 0.0,
        "source": "fallback",
    }
