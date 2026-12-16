# Takvim izleyici

CISIA'nın resmî CENT-S takvimini (testcisia.it) 5 dakikada bir kontrol eder.
Yeni oturum eklendiğinde veya bir oturumda kayıt açıldığında WhatsApp mesajı gönderir (CallMeBot).

Gizli anahtarlar (Settings → Secrets and variables → Actions):
- `WA_TELEFON` — uluslararası formatta telefon, ör. +905xxxxxxxxx
- `WA_APIKEY` — CallMeBot'un WhatsApp'tan gönderdiği anahtar

Deneme: Actions → "Takvim kontrol" → Run workflow → "Deneme WhatsApp mesajı gönder".
