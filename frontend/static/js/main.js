const NO_IMAGE = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="150" height="210"><rect width="100%" height="100%" fill="#eee"/><text x="50%" y="50%" text-anchor="middle" fill="#888">No Image</text></svg>');

// 외부 데이터는 textContent로만 넣어 스크립트 삽입을 막음
function make(tag, text = '', className = '') {
    const el = document.createElement(tag);
    el.textContent = text;
    el.className = className;
    return el;
}

function showRow(body, text) {
    const row = make('tr');
    const cell = make('td', text);
    cell.colSpan = 3;
    cell.style.textAlign = 'center';
    row.appendChild(cell);
    body.appendChild(row);
}

// 1. 카드 리스트 검색 함수
async function searchCards() {
    const input = document.getElementById('searchInput');
    const query = input.value.trim();
    
    // HTML의 id="langSelect"와 일치시킴
    const langSelect = document.getElementById('langSelect');
    // 사용자가 선택한 값 (EN 또는 JP)을 가져옴
    const selectedLang = langSelect ? langSelect.value : 'EN';

    if (!query) {
        alert("검색하실 포켓몬 이름을 입력해주세요!");
        return;
    }

    const cardListSection = document.getElementById('cardListSection');
    const cardList = document.getElementById('cardList');
    const priceSection = document.getElementById('priceResultSection');
    
    cardList.innerHTML = '<p style="text-align:center; width:100%; padding: 40px;">🔍 데이터를 찾는 중입니다...</p>';
    cardListSection.classList.remove('hidden');
    priceSection.classList.add('hidden'); 

    try {
        // 서버 API 호출 시 language 파라미터에 EN 또는 JP 전달
        const response = await fetch(`/api/search?name=${encodeURIComponent(query)}&language=${selectedLang}`);
        if (!response.ok) throw new Error("서버 응답 오류");
        
        const cards = await response.json();
        cardList.innerHTML = '';

        if (!cards || cards.length === 0) {
            cardList.innerHTML = '<p style="text-align:center; width:100%; padding: 40px;">해당하는 카드가 없습니다.</p>';
            return;
        }

        cards.forEach(card => {
            const el = make('div', '', 'card-item');
            const img = make('img');
            img.alt = card.name || '';
            img.onerror = () => { img.onerror = null; img.src = NO_IMAGE; };
            img.src = card.image_url || NO_IMAGE;

            const info = make('div', '', 'card-info');
            const button = make('button', '시세 확인');
            button.onclick = () => getPrices(card.name, card.series || '', card.number || '',
                card.series_id || '', card.language || (selectedLang === 'JP' ? 'ja' : 'en'));
            info.append(make('h4', card.name),
                make('p', `${card.series || 'Unknown Set'} (${card.series_id || '-'})`, 'series-info'),
                make('p', `#${card.number || '??'}`, 'number-info'), button);
            el.append(img, info);
            cardList.appendChild(el);
        });

    } catch (error) {
        console.error("검색 중 오류:", error);
        cardList.innerHTML = '<p style="text-align:center; width:100%; padding: 40px; color:red;">데이터를 가져오는 중 오류가 발생했습니다.</p>';
    }
}

// 2. 이베이 시세 가져오기 함수
async function getPrices(name, series, number, series_id, language) {
    const priceSection = document.getElementById('priceResultSection');
    const loading = document.getElementById('loading');
    const tableBody = document.getElementById('priceTableBody');
    
    priceSection.classList.remove('hidden');
    loading.classList.remove('hidden');
    tableBody.innerHTML = '';
    
    priceSection.scrollIntoView({ behavior: 'smooth' });

    try {
        const response = await fetch('/api/price', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ 
                name: name, 
                series: series, 
                number: number,
                series_id: series_id,
                lang: language // 'ja' 또는 'en'이 전달됨
            })
        });

        const prices = await response.json();
        if (!response.ok) throw new Error(prices.error || '시세 데이터를 가져오지 못했습니다.');
        loading.classList.add('hidden');

        if (prices.length === 0) {
            showRow(tableBody, '조건에 맞는 판매 중인 매물이 없습니다.');
            return;
        }

        const values = prices.map(p => Number(p.price)).sort((x, y) => x - y);
        const mid = Math.floor(values.length / 2);
        const median = values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) / 2;
        showRow(tableBody, `${values.length}건 · 중앙값 ${median.toFixed(2)} · 최저 ${values[0].toFixed(2)} · 최고 ${values[values.length - 1].toFixed(2)} ${prices[0].currency}`);

        prices.forEach(item => {
            const row = make('tr');
            const title = make('td');
            if (item.link.startsWith('https://')) {
                const a = make('a', item.title);
                a.href = item.link;
                a.target = '_blank';
                a.rel = 'noopener';
                title.appendChild(a);
            } else {
                title.textContent = item.title;
            }
            row.append(title, make('td', `${item.price} ${item.currency}`), make('td', item.listed_date));
            tableBody.appendChild(row);
        });
    } catch (error) {
        console.error('시세조회 오류:', error);
        loading.classList.add('hidden');
        showRow(tableBody, error.message);
    }
}
