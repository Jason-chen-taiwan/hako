import reverse_geocoder as rg

from .db import connect


# reverse_geocoder only has English names; Chinese for places in this library, English otherwise
ZH = {
    'Banqiao': '板橋', 'Chang-hua': '彰化', 'Daxi': '大溪', 'Douliu': '斗六', 'Fengshan': '鳳山', 'Fengyuan': '豐原',
    'Hengchun': '恆春', 'Hsinchu': '新竹', 'Hualian': '花蓮', 'Jiayi Shi': '嘉義', 'Kaohsiung': '高雄', 'Lugu': '鹿谷',
    'Ma-kung': '馬公', 'Miaoli': '苗栗', 'Nantou': '南投', 'Puli': '埔里', 'Taibao': '太保', 'Taichung': '臺中',
    'Tainan': '臺南', 'Taipei': '臺北', 'Taitung City': '臺東', 'Taitung': '臺東', 'Taoyuan City': '桃園',
    'Taoyuan': '桃園', 'Xinying': '新營', 'Yilan': '宜蘭', 'Yujing': '玉井', 'Zhongxing New Village': '中興新村',
    'Zhubei': '竹北', 'Amagasaki': '尼崎', 'Kaizuka': '貝塚', 'Kyoto': '京都', 'Muko': '向日', 'Osaka-shi': '大阪',
    'Uji': '宇治', 'Jeju-si': '濟州市', 'Seogwipo': '西歸浦', 'Gaigeturi': '濟州', 'Orlando': '奧蘭多',
    'San Francisco': '舊金山', 'South San Francisco': '南舊金山', 'Stanford': '史丹佛', 'Sausalito': '索薩利托',
    'Pacifica': '帕西菲卡', 'Millbrae': '密爾布瑞', 'Colma': '科爾馬', 'Merritt Island': '梅里特島',
    'Titusville': '泰特斯維爾', 'Paradise': '拉斯維加斯', 'Spring Valley': '拉斯維加斯',
    'Taiwan': '台灣', 'Florida': '佛羅里達州', 'California': '加州', 'Nevada': '內華達州', 'Colorado': '科羅拉多州',
    'Jeju-do': '濟州道', 'Hyogo': '兵庫縣', 'Osaka': '大阪府',
}


def place_name(r):
    return f"{ZH.get(r['name'], r['name'])}, {ZH.get(r['admin1'], r['admin1'])}, {r['cc']}"


def run():
    con = connect()
    rows = con.execute('SELECT id, lat, lon FROM media WHERE lat IS NOT NULL AND place IS NULL').fetchall()
    if rows:
        res = rg.search([(r['lat'], r['lon']) for r in rows], mode=1)  # mode=1: no multiprocessing (Windows)
        with con:
            con.executemany('UPDATE media SET place=? WHERE id=?',
                            [(place_name(x), r['id']) for x, r in zip(res, rows)])
    print('places:', len(rows))
