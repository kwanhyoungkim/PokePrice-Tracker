from flask import Flask, render_template, request, jsonify
import requests
import os
import json
import re
from dotenv import load_dotenv
from main import PokemonPriceApp
from backend.scraper.ebay_scraper import EbayError

load_dotenv()

base_dir = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__,
    static_folder=os.path.join(base_dir, 'frontend', 'static'),
    template_folder=os.path.join(base_dir, 'frontend', 'templates')
)

# 경로 설정
JSON_PATH = os.path.join(base_dir, 'backend', 'data', 'pokemon_names.json')
JSON_JP_PATH = os.path.join(base_dir, 'backend', 'data', 'all_cards_jp.json')
JSON_EN_PATH = os.path.join(base_dir, 'backend', 'data', 'all_cards_en.json')

# DB 및 스크래퍼 로직 인스턴스
price_app = PokemonPriceApp()

def load_json_file(file_path):
    if not os.path.exists(file_path):
        print(f"⚠️  경고: {file_path} 없음")
        return []
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"❌ 로드 에러: {e}")
        return []

# 데이터 사전 로드 (검색 속도 향상)
POKEMON_MASTER_MAP = {item['korean_name']: item for item in load_json_file(JSON_PATH)}
CARDS_JP_LOCAL = load_json_file(JSON_JP_PATH)
CARDS_EN_LOCAL = load_json_file(JSON_EN_PATH)

@app.route('/')
def index():
    return render_template('index.html')



def translate(text):
    """'리자몽 ex'처럼 뒤에 말이 붙어도 이름을 찾아 (영문, 일문)으로 변환"""
    for ko in sorted(POKEMON_MASTER_MAP, key=len, reverse=True):
        if text.startswith(ko):
            info, rest = POKEMON_MASTER_MAP[ko], text[len(ko):].strip()
            return (f"{info['english_name']} {rest}".strip().lower(),
                    info.get('japanese_name', '') + rest.lower())
    return text.lower(), ""


def filter_by_name(cards, eng_name, jp_name):
    """단어 단위 일치를 우선('mew'에 Mewtwo 제외), 없으면 부분 일치"""
    def norm(s):
        return (s or '').lower().replace('-', ' ')
    word = re.compile(rf"(?<![a-z]){re.escape(norm(eng_name))}(?![a-z])")
    # 일본어 이름 뒤에 가타카나가 이어지면 다른 포켓몬 (ミュウ / ミュウツー)
    jp = jp_name.replace(' ', '')
    jp_word = re.compile(re.escape(jp) + r"(?![ァ-ヺー])") if jp else None
    exact = [c for c in cards if word.search(norm(c.get('name')))
             or (jp_word and jp_word.search((c.get('name') or '').lower().replace(' ', '')))]
    return exact or [c for c in cards if norm(eng_name) in norm(c.get('name'))]


@app.route('/api/search')
def search_cards():
    name_input = request.args.get('name', '').strip()
    raw_lang = (request.args.get('language') or request.args.get('lang') or 'EN').upper()
    target_lang = 'ja' if raw_lang == 'JP' else 'en'

    if not name_input:
        return jsonify([])

    # 1. 이름 정보 확보
    eng_name, jp_name = translate(name_input)

    final_results = {}

    # 2. 로컬 데이터 검색 (강화된 매칭)
    local_source = CARDS_JP_LOCAL if target_lang == 'ja' else CARDS_EN_LOCAL
    for c in filter_by_name(local_source, eng_name, jp_name if target_lang == 'ja' else ''):
        final_results[c.get('id')] = {
            'id': c.get('id'), 'name': c.get('name'), 'series': c.get('series'),
            'series_id': c.get('series_id'), 'number': c.get('number'),
            'image_url': c.get('image'), 'language': target_lang
        }

    # 3. TCGdex API '전체 카드' 엔드포인트 활용
    try:
        api_lang = 'ja' if target_lang == 'ja' else 'en'
        url = f"https://api.tcgdex.net/v2/{api_lang}/cards"
        
        res = requests.get(url, params={'name': (jp_name or eng_name) if target_lang == 'ja' else eng_name}, timeout=5)
        
        if res.status_code == 200:
            for card in filter_by_name(res.json(), eng_name, jp_name):
                cid = card.get('id')
                if cid not in final_results:
                    img = card.get('image')
                    final_results[cid] = {
                        'id': cid,
                        'name': card.get('name'),
                        'series': card.get('set', {}).get('name'),
                        'series_id': card.get('set', {}).get('id'),
                        'number': card.get('localId'),
                        'image_url': f"{img}/low.jpg" if img else "",
                        'language': api_lang
                    }

        if target_lang == 'ja' and len(final_results) < 15:
            res_fb = requests.get(url, params={'name': eng_name}, timeout=5)
            if res_fb.status_code == 200:
                for card in res_fb.json():
                    cid = card.get('id')
                    if cid not in final_results:
                        img = card.get('image')
                        final_results[cid] = {
                            'id': cid, 'name': card.get('name'),
                            'series': card.get('set', {}).get('name'),
                            'series_id': card.get('set', {}).get('id'),
                            'number': card.get('localId'),
                            'image_url': f"{img}/low.jpg" if img else "",
                            'language': 'ja'
                        }
    except Exception as e:
        print(f"API Error: {e}")

    return jsonify(list(final_results.values()))

def card_number(number, series_id):
    """eBay 제목에 흔한 '025/198' 형식으로 변환 (세트 총수를 아는 경우)"""
    total = price_app.set_data.get('id', {}).get(series_id.lower(), {}).get('printedTotal')
    if number.isdigit() and total:
        return f"{number.zfill(3)}/{str(total).zfill(3)}"
    return number


@app.route('/api/price', methods=['POST'])
def get_prices():
    data = request.get_json(silent=True) or {}
    name = str(data.get('name') or '')
    if not name:
        return jsonify({"error": "카드 이름이 필요합니다."}), 400
    number = str(data.get('number') or '')
    series = str(data.get('series') or '')
    series_id = str(data.get('series_id') or '')

    if str(data.get('lang', 'en')).lower() == 'ja':
        queries = [f"Japanese {name} {number} {series_id}", f"Japanese {name} {series_id}"]
    else:
        num = card_number(number, series_id)
        queries = [f"{name} {num} {series} Pokemon", f"{name} {num} Pokemon"]

    found = {}
    try:
        for query in queries:
            print(f"🌐 [eBay 쿼리] {query}")
            for item in price_app.scraper.fetch_recent_sales(query):
                found.setdefault(item['link'] or item['title'], item)
            if len(found) >= 5:
                break
    except EbayError as e:
        print(f"❌ {e}")
        return jsonify({"error": "eBay 연결에 실패했습니다. 키와 네트워크를 확인하세요."}), 502
    return jsonify(list(found.values())[:10])


if __name__ == '__main__':
    app.run(debug=os.getenv('FLASK_DEBUG') == '1', host='127.0.0.1', port=5001)
