# escpos-kit

[English](README.md)

ESC/POS termal fiş yazıcıları için küçük bir araç. Metin şablonları, logolar, QR kodlar ve barkodlar basar; yazıcı yokken aynı işi PNG olarak çizer. Varsayılan ayar, 80 mm Sunlux fiş yazıcısıdır (576 nokta, POS-80 sınıfı). 58 mm rulo bir ayar değişikliğidir.

![Örnek fiş](examples/previews/receipt.png)

Yukarıdaki görüntü önizlemedir, kâğıdın taraması değildir. Gri kesik çizgi kesicinin yerini gösterir; kâğıda basılmaz.

## Ne basar

- Hizalama, kalın, altı çizili, siyah üstüne beyaz, Font A/B, çift genişlik ve çift yükseklik
- Ürün ve fiyat sütunları
- Ayraç, boş satır ve kesim
- PNG ve JPEG görseller; Sunlux'ta `ESC *` 24 noktalık şeritler (ayarlanırsa `GS v 0` veya `GS ( L`), Floyd–Steinberg titreme veya eşik
- QR, Code 128, Code 39, EAN-13 ve EAN-8; yazıcının kendi QR komutu güvenilmez olduğu için görüntü olarak
- İstenirse yazıcının kendi ESC/POS QR komutu
- Yerel görsel tasarımcı (`escpos-kit designer`); JSON kaydeder, komut satırı basar

Türkçe harfler (ç ğ ı İ ö ş ü ve büyükleri) `FS .` ve `ESC t` sonrasında IBM 857 olarak gider. `ş Ş ğ Ğ ı İ` içeren satırlar, denemeyle bulunan bir kod sayfası seçilene kadar bitmap'tir. Ayrıntı: [Türkçe harfler](#türkçe-harfler).

## Kurulum

Python 3.10 veya daha yeni.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Windows'ta kuyruk eklentisini de kurun:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[windows]"
```

Önizleme, Türkçe harf içeren bir eş aralıklı yazı tipi kullanır. Debian ve Ubuntu: `sudo apt install fonts-dejavu-core`. macOS ve Windows'ta Courier New veya Consolas vardır; önizleme onları kullanır.

## Yazıcısız deneme

```sh
escpos-kit preview examples/receipt.yaml -o receipt.png
escpos-kit preview examples/logo-qr.yaml -o logo-qr.png
escpos-kit preview examples/full-showcase.yaml -o full-showcase.png
```

`--scale 2` (varsayılan) her yazıcı noktası için iki piksel çizer. `--scale 1` bire bir noktadır.

![Logo, QR ve barkod](examples/previews/logo-qr.png)

`examples/full-showcase.yaml`, her yerleşim özelliğini kullanan tek bir Örnek Kafe fişidir: logo, her iki yazı tipi, kalın, altı çizili, siyah üstüne beyaz, çift genişlik, çift yükseklik ve ikisi birden, üç ayraç biçimi, satır kıran ürün adları, QR ve barkod. ![Tüm özellikler](examples/previews/full-showcase.png)

```sh
escpos-kit print-text examples/full-showcase.yaml
```

## Yazıcı ayarı

Örneği kopyalayıp düzenleyin:

```sh
cp examples/escpos-kit.example.yaml escpos-kit.yaml
```

Program sırayla `./escpos-kit.yaml`, `./escpos-kit.json` ve `~/.config/escpos-kit/config.yaml` dosyalarına bakar. `escpos-kit.yaml` git tarafından yok sayılır; yazıcı adresi depoda durmaz.

```yaml
profile: sunlux-80
connection: usb   # usb, cups, windows, network veya file
paper: 80mm
codepage: cp857
codepage_number: 79
```

| `connection` | Baytların gittiği yer |
| --- | --- |
| `usb` | macOS CUPS USB arka ucu. Sunlux POS-80, `usb://Printer/POS-80` olarak görünür. Kuyruk gerekmez. |
| `cups` | macOS veya Linux'ta bir CUPS kuyruğu: `lp -d AD -o raw`. `printer_name` gerekir. |
| `windows` | pywin32 ile tek bir RAW kuyruk işi. `printer_name` verin; null varsayılan yazıcıdır. |
| `network` | Ham TCP, çoğu zaman 9100. `host` gerekir. |
| `file` | ESC/POS baytlarını `output` dosyasına yazar. |

Örnekteki `192.0.2.10` bir belgeleme adresidir ([RFC 5737](https://www.rfc-editor.org/rfc/rfc5737)), yazıcı değildir. Kendi adresinizle değiştirin.

Profiller:

| Profil | Kâğıt | Nokta | Font A sütun | Kod sayfası |
| --- | --- | --- | --- | --- |
| `sunlux-80` | 80 mm | 576 | 42 | CP857, `ESC t 79` |
| `sunlux-58` | 58 mm | 384 | 32 | CP857, `ESC t 79` |
| `epson-80` | 80 mm | 576 | 48 | CP857, `ESC t 13` |

576 noktalık kafada Font A 12×24'tür; 48 sütun satırı doldurur. Sunlux varsayılanı 42 sütundur ve sağda küçük bir boşluk bırakır. Satırın tamamı için `columns: 48` yazın. Font B (9 nokta) bunun 4/3'ü kadar sütun kullanır (42 iken 56).

Her iş bir kez gönderilir. Zaman aşımında yeniden basmadan önce kâğıda bakın. İkinci gönderim ikinci fiş çıkarabilir.

## Komutlar

```sh
escpos-kit print-text examples/receipt.yaml
escpos-kit print-text examples/full-showcase.yaml
escpos-kit print-design examples/designs/ornek-kafe.json --data examples/designs/order.json
escpos-kit designer
escpos-kit print-image examples/logo.png --dither threshold
escpos-kit qr "https://example.com/menu"
escpos-kit qr "https://example.com/menu" --native
escpos-kit barcode ORNEK001 --type code128
escpos-kit print-text examples/receipt.yaml --preview /tmp/receipt.png
escpos-kit codepage-test
```

`--config`, `--connection`, `--host`, `--port`, `--printer-name`, `--paper`, `--codepage`, `--codepage-number`, `--text-mode`, `--image-mode` ve `--column-spacing` o çalıştırma için dosyayı ezer. `--no-cut` kâğıdı kesmez.

## Görseller

Logo, QR ve barkod aynı 1 bitlik görüntüdür. Üç komut taşıyabilir:

| `image_mode` | Komut | Ne zaman |
| --- | --- | --- |
| `column` | `ESC *` kip 33, 24 noktalık şeritler | Sunlux varsayılanı. Her şerit `1B 2A 21`, ardından satır atlama. |
| `raster` | `GS v 0`, en çok 255 satırlık şeritler | Epson ve bu komutu gerçekten işleyen Sunlux yazılımı. |
| `graphics` | `GS ( L` kaydet, sonra bas | Epson tipi. Sunlux kılavuzunda bu komut yok. |

İlk donanım denemesindeki Sunlux POS-80, `GS v 0` komutunu işlemedi. Bitmap baytları CP857 karakteri olarak basıldı (`n`, `a`, `L`, dolu kutular). Baytlar bozulmamıştı: aynı bağlantıda, `ESC` komutlarının içinde aynı `0x00` baytlarıyla giden metin fişi doğru basıldı. `ESC *`, o yazıcının kılavuzundaki diğer resim komutudur; varsayılan odur. Şeritler 24 noktadır, böylece tek bir resim küçük alma tamponunu doldurmaz.

`column_spacing`, şeritler arasındaki `ESC 3` değeridir. Bu değer nokta cinsindenyse 24 şeritleri bitiştirir. Şeritler üst üste biniyorsa besleme kısadır: 30, sonra 43 deneyin (kılavuzdaki 1/360 inç biriminde 24 nokta, 43'tür). Şeritler arasında beyaz çizgi varsa besleme uzundur: 16 deneyin.

## Şablon

YAML veya JSON, aynı anahtarlar. Düz bir satır metindir.

```yaml
lines:
  - text: "ÖRNEK KAFE"
    align: center      # left, center, right
    bold: true
    underline: true
    size: large        # normal, large, wide, tall
    font: a            # a veya b
    invert: true       # siyah üstüne beyaz (GS B)
  - left: "Çay"
    right: "15 TL"
    bold: true
  - rule: "-"
  - rule:
      title: "Ödeme"
  - feed: 1
  - image: logo.png    # şablon dosyasına göre yol
    width: 576         # nokta, ya da full, ya da native
    dither: threshold  # floyd veya threshold
  - qr: "https://example.com/menu"
    width: 260
    # native: true
  - barcode: "ORNEK001"
    type: code128      # code128, code39, ean13, ean8
```

`size: large` çift genişlik ve çift yüksekliktir. Adlandırılmış boy yetmezse `width` ve `height` ayrı ayrı 1 ile 8 arasındadır. Ürün satırları doldurulur; fiyat sağa yaslanır, satır ortalanmaz. EAN-13, 12 hane (kontrol hanesi eklenir) veya 13 hane (kontrol hanesi doğrulanır) kabul eder.

`invert: true`, `GS B` gönderir. Bu açıkken yazıcı alt çizgiyi basmaz; önizleme de basmaz. Normalden yüksek bir satırın (`size: tall`, `size: large` veya 1'den büyük `height`) önüne `ESC J` konur ve satır `ESC 3` ile basılır. `GS !` satır aralığını büyütmez; fazla noktalar bir üst satıra taşar. Ardından `ESC 2` eski aralığı geri getirir. CP857'de Türkçe harfler bir bayttır; çift genişlikte satıra yarısı kadar karakter sığar.

Aynı belge JSON olarak:

```json
{"lines": [{"text": "ÖRNEK KAFE", "align": "center", "bold": true, "size": "large"}]}
```

YAML'de `cut: "none"` yazın. Tırnaksız `no` boolean olur ve ayrıştırıcı bunu reddeder.

## Tasarımcı

`escpos-kit designer`, `http://127.0.0.1:8765/` adresinde bir sayfa açar ve tarayıcıyı başlatır. Sayfa bu programdan gelir. İnternetten bir şey yüklemez; Node veya bir derleme adımı gerekmez. `--listen 8765` kapıyı değiştirir. `--no-open` tarayıcıyı açmaz.

Kâğıt 80 mm'de 576, 58 mm'de 384 noktadır. Metin, sütunlu satır, tekrarlayan ürün satırı, görsel, QR, barkod, ayraç ve boşluk eklenir. Bunlar bir **akış** bandındadır ve yerli metin komutlarıyla basılır (görsel, QR ve barkod yine resim komutunu kullanır). `ş Ş ğ Ğ ı İ` içeren bir akış satırı, `text_mode` `native` değilse bitmap olur. **Serbest** bant bir nokta tuvalidir: metin, görsel, QR, barkod, kutu, elips veya çizgiyi sürükleyip boyutunu değiştirirsiniz. Yeni QR, kâğıda sığan bir karedir. Bant, ekledikçe ve sürükledikçe uzar; alt kenarından tutup boş kâğıt da ekleyebilirsiniz. Sürükleme kâğıt genişliğinin içinde kalır. Sayfa tuvali ekranda ölçer, böylece yakınlaştırılmış tarayıcıda da öğeler nokta cinsinden hareket eder. Kâğıttan taşan kutu içeri alınır, öğe işaretlenir ve önizleme yine çizilir. Serbest bant tek bir bitmap olarak çizilir ve `ESC *` ile gider; Sunlux'ta logoyu basan yolun aynısı. Bir fişte ikisi karışabilir: akış satırları, sonra kutulu bir damga, sonra yine akış.

`{{table}}`, `{{total}}` ve `{{items}}` yer tutucudur. `"type": "repeat", "over": "items"` bloğu, listedeki her nesne için bir kez basılır; adet, ad ve fiyat sütunlarda kalır, uzun ad alt satıra akar. `skip_empty: true` not boşsa o satırı atlar. Tasarımcıdaki önizleme, komut satırının kullandığı aynı çiziciyi kullanır.

Kaydet, bir JSON dosyası indirir. Yazdır, `escpos-kit.yaml` içindeki yazıcıya gönderir.

```sh
escpos-kit print-design examples/designs/ornek-kafe.json --data examples/designs/order.json
```

`examples/designs/ornek-kafe.json`, Örnek Kafe vitrinidir: logo, biçimler, Türkçe harfler, ürün satırları, QR, barkod ve altta serbest yerleşimli bir damga. Tasarımdaki görsel yolları tasarım dosyasına göredir. Tarayıcıda yüklenen resim JSON'un içine gömülür.

Sayfa Türkçe açılır. English düğmesi yazıları değiştirir.

## Kütüphane

```python
from escpos_kit import Config, Printer, load_template

config = Config.from_profile("sunlux-80", connection="network", host="192.0.2.10")
printer = Printer(config)
printer.print_template("examples/receipt.yaml")
printer.print_image("examples/logo.png", dither="threshold")
printer.print_qr("https://example.com/menu")

document = load_template("examples/receipt.yaml")
payload = printer.encode(document)          # bayt; henüz gönderilmez
printer.preview(document, "receipt.png", scale=2)
```

Belgeyi kodla da kurabilirsiniz:

```python
from escpos_kit import Document

document = Document()
document.text("ÖRNEK KAFE", align="center", bold=True, size="large")
document.columns("Çay", "15 TL")
document.qr("https://example.com/menu")
```

## Türkçe harfler

Metin Python'un `cp857` kod çözücüsüyle yazılır. `ESC @` sonrasında `FS .` (`1C 2E`) ve ardından `ESC t n` (`1B 74 n`) gider. `FS .` Çin/Kanji kipini kapatır. Sunlux ve Xprinter türevlerinde bu kip çoğu zaman açıktır; açıkken yazıcı `ESC t` komutunu yok sayar ve CP437'de kalır.

| | CP857 | CP437 bu baytı şöyle çizer |
| --- | --- | --- |
| ç ğ ı İ ö ş ü | `87 A7 8D 98 94 9F 81` | ç º ì ÿ ö ƒ ü |
| Ç Ğ Ö Ş Ü | `80 A6 99 9E 9A` | Ç ª Ö ₧ Ü |

ç ö ü ve büyükleri CP437 ile CP857'de aynı bayttır; kod sayfası değişmese de doğru görünürler. `ş` (`9F`) `ƒ` gibi, `İ` (`98`) `ÿ` gibi, `ğ` (`A7`) `º` gibi çıkıyorsa yazıcı hâlâ CP437'tedir. `Çiğ`, `80 69 A7` baytlarıdır. ASCII `Cig` değildir.

Üretimdeki yazdırma köprüsü kod sayfası seçmiyordu. Türkçeyi ASCII'ye katlıyordu (`İstanbul` → `Istanbul`, `Çiğ` → `Cig`) ve bu baytları varsayılan yazı tipine gönderiyordu. O fişler bu yüzden okunaklıydı. Bu program harfleri korur; katlamaz.

`text_mode` satırın nasıl gideceğini seçer:

- `auto` (varsayılan). `ş Ş ğ Ğ ı İ` içeren satır, eş aralıklı yazı tipiyle çizilir ve logoyla aynı `ESC *` yoluyla bitmap gider. Diğer satırlar yerli metin kalır. Hiçbir kod sayfası tutmasa da Türkçe basılır.
- `native`. Her satır kod sayfası baytıdır. `codepage-test` doğru indeksi bulunca bunu kullanın.
- `raster`. Her metin satırı bitmap'tir.

```yaml
text_mode: auto
codepage: cp857
codepage_number: 13
```

İndeksi tek fişle bulun. Numara ile `857` / `1254` ASCII'dir, CP437'de de okunur. `857` satırları CP857 baytıdır. `1254` satırları Windows-1254 baytıdır.

```sh
escpos-kit codepage-test
```

`şŞğĞıİ` doğru görünen satırın `n` değerini `codepage_number` yapın. Satır `1254` diyorsa `codepage: cp1254` de yazın. Bu harflerin yazıcı yazı tipiyle gitmesini isterseniz `text_mode: native` yapın. `--pages 13,34,79` yalnız o indeksleri basar.

Türk lirası işareti CP857, CP1254 ve ISO-8859-9 içinde yoktur; `₺` yerine `TL` gider. Kod sayfasının tutmadığı başka bir karakter, tek bayt gönderilmeden işi durdurur.

Bilinen indeksler (fiş bunları basar):

- **Epson TM:** PC857 **13**. WPC1254 **34**.
- **Bazı kurulum çizelgeleri:** PC857 olarak **79**. Denenen Sunlux 79'u yok saydı ve CP437'de kaldı.
- **Başka bir çizelgede WPC1254:** **48**. Fiş, 16, 33, 34, 35, 47, 48 ve 49 için CP1254 baytı gönderir.

İndeksi yazıcıdan okumak için: kapatın, FEED'e basılı tutun, açın, kendi test baskısı başlayınca FEED'i bırakın. PC857, WPC1254 veya Turkish satırının yanındaki numarayı kullanın.

## Sunlux yazıcıda deneme

Önce önizleyin (`escpos-kit preview …`). Sonra bir kopya basın ve yeniden basmadan önce kâğıdı okuyun.

### macOS, USB

Sunlux POS-80'i süren yol budur: CUPS USB arka ucu, PDF kuyruğu değil.

1. Yazıcıyı bağlayıp açın.
2. `lpinfo --include-schemes usb -v` tek bir `direct usb://Printer/POS-80…` satırı göstermelidir. Birden fazla eşleşme reddedilir; fazla yazıcıyı çıkarın.
3. `escpos-kit.yaml` içinde `connection: usb`, `usb_host: Printer`, `usb_path: /POS-80`.
4. `escpos-kit print-text examples/receipt.yaml`
5. ç ğ ı İ ö ş ü harflerini, kalın yazıyı, büyük başlığı ve kesimi kontrol edin. Ardından `escpos-kit print-image examples/logo.png` ve `escpos-kit qr "https://example.com/menu"`.

Yazıcı zaten bir CUPS kuyruğuysa `connection: cups` ve `printer_name` de olur (`lp -o raw`).

### Windows

1. Ham ESC/POS kabul eden bir kuyruk kurun. PDF veya ofis sürücüsü bu baytları basmaz.
2. `pip install pywin32`
3. Kuyrukları listeleyin:

   ```powershell
   py -c "import win32print; print([p[2] for p in win32print.EnumPrinters(2)])"
   ```

4. `connection: windows` ve `printer_name` olarak bu adı yazın (null varsayılan yazıcıdır). Addaki ters bölü, JSON ve YAML'de kaçar.
5. Örnek fişi basıp kâğıdı kontrol edin.

### Ağ

`connection: network`, `host` yazıcının adresi, `port: 9100`. Birçok Sunlux 9100 dinler. Örnekteki adres gerçek bir yazıcı değildir.

### 58 mm

`profile: sunlux-58` veya `paper: 58mm`. Bu, 384 nokta ve 32 Font A sütunudur.

## Testler

```sh
python -m unittest discover -s tests -v
```

GitHub Actions bunu Python 3.11 ve 3.12 üzerinde çalıştırır. Testler ESC/POS baytlarını, şablonları, raster paketlemeyi, QR ve barkodu, PNG önizlemeyi ve arka uçları (sahte Windows kuyruğu ve yerel bir TCP soketi) denetler. Bir yazıcıya bağlanmazlar.

## Lisans

[MIT](LICENSE).
