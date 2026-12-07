# №37 — BackupGuard
DevOps ортасында автоматты резервтік көшіру және қалпына келтіру жүйесі.

Топ: Набиева Аружан Талгатовна, Тоқтыбай Аружан Бейбіт қызы, Рахым Асыл.
Бастапқы Bash прототипіндегі файлдарды көшіру идеясын SQLite, веб-интерфейс,
Docker, GitHub Actions, Ansible, Prometheus және Grafana арқылы кеңейттік.

## Windows 10/11: толық іске қосу
Docker Desktop (WSL2 backend), Git және Python 3.12 орнатыңыз. Docker Desktop іске қосулы болсын.
ZIP-ті ашып, осы README тұрған каталогқа PowerShell арқылы кіріңіз:
```powershell
docker compose config
docker compose up -d --build --wait
docker compose ps
```
- Қосымша: http://localhost:8080
- Prometheus: http://localhost:9090/targets
- Grafana: http://localhost:3000 (admin / local-demo-change-me; жергілікті демо ғана).
  Dashboards → BackupGuard monitoring.
- Құпиясөзді өзгерту үшін алғашқы іске қосуға дейін: `$env:GRAFANA_PASSWORD="өз-күрделі-құпиясөзіңіз"`.
- Автоматты backup әдетте 300 секундта бір рет. Көрсету үшін
  `$env:BACKUP_INTERVAL_SECONDS="30"` және `docker compose up -d`.
- `docker compose down` сервистерді тоқтатады, volume сақталады.
  **Өз дерегі бар жүйеде down -v қолданбаңыз.** CI ғана уақытша volume-ды жояды.

## Docker жоқ болса: жергілікті режим
```powershell
python -m unittest discover -s tests -v
python app.py
```
Браузерде http://127.0.0.1:8080. Басқа PowerShell терезесінде:
```powershell
python tests/smoke.py
```
Бұл режим тек қолданбаны іске қосады. Grafana, Prometheus және контейнерлер үшін Docker қажет.

## GitHub репозиторийі
Бұрынғы жеке репозиторийді clone жасап, файлдарды жаңа тармаққа көшіріңіз; ескі кодты жоймаңыз.
```bash
git checkout -b feature/backupguard-devops
git add .
git commit -m "Add BackupGuard web app, Docker, CI and monitoring"
git push -u origin feature/backupguard-devops
```
GitHub → Pull requests → New pull request → review → merge. Actions бөлімінде
BackupGuard CI/CD workflow ашыңыз. Сәтті run-ның URL-ін есепке енгізіңіз.
Мүшелер өз міндетіне сай нақты commit жасайды; жалған commit тарихын құрмаңыз.

## Ansible (Ubuntu немесе WSL)
Docker Desktop WSL integration қосулы және docker compose қолжетімді болуы тиіс.
```bash
ansible-playbook -i localhost, ansible/deploy.yml --syntax-check
ansible-playbook -i localhost, ansible/deploy.yml
```
Playbook Compose сервисін іске қосады, health endpoint-ті тексереді.
Ansible орнатылуы керек. Қайта іске қосу Compose күйін салыстырады.

## Қорғаудағы қауіпсіз демо
1. Веб-қосымшадағы деректер базасына «A» жазбасын қосыңыз.
2. Backup батырмасын басып, архив атауын тіркеңіз.
3. «B» жазбасын қосыңыз.
4. Бірінші архивті таңдаңыз және Recovery басыңыз. Қалпына келген snapshot-та
   «B» жоқ, ал бастапқы деректерде ол сақталады.
5. `docker compose exec app ls -l /data/archives /data/restored` командасын көрсетіңіз.
6. Prometheus targets және Grafana dashboard-та метрикаларды тексеріңіз.
7. Actions жасыл run, тесттер, build, deploy, monitoring және pipeline-log artifact көрсетіңіз.

## Құрылым
- app.py: HTTP интерфейс, SQLite, backup/restore, scheduler, метрикалар.
- source/: бұрынғы жобаның үлгі файлдары.
- Dockerfile, compose.yml: контейнер және сервистер.
- .github/workflows/ci.yml: тест, image build, жергілікті тестілік deploy, smoke және мониторинг.
- ansible/deploy.yml: жергілікті орналастыруды автоматтандыру.
- monitoring/: Prometheus scrape + alert, Grafana provisioning.
- tests/: 10 автоматты функционалдық және HTTP тест, smoke.py.
- docs/: есеп, қорғау презентациясы, тест журналы, дәлелдер мен чек-парақ.

## Дәлелдер және шектеулер
Python тесттері мен HTTP smoke тесті нақты орындалды. Docker CLI бұл әзірлеу
ортасында жоқ болғандықтан, Docker/GitHub Actions/Ansible/Prometheus/Grafana-ның
нақты іске қосылуын өз компьютеріңізде растаңыз. Суреттерді docs/evidence ішіне
сақтап, есептің қосымшасына салыңыз. Толық сценарий docs/DEFENSE.md ішінде.
Жоба тек жергілікті оқу прототипі: root емес контейнер, localhost binding,
CSRF token, SQLite parameterized query, SHA-256, архив атауы мен жолын тексеру.
SHA-256 қасақана өзгертілген manifest-ті аутентификацияламайды. TLS, пайдаланушы
авторизациясы, шифрлау, off-site backup, retention және диск квотасы өндірістік
ортаға дейін бөлек іске асырылуы керек. Source файлдары оқу деректері; толық
backup лимиті 25 MiB. Метрикалар процесс қайта қосылғанда есептеуін жаңадан бастайды.
RPO ≈ 300 с тек жоспарлау сәтті әрі үздіксіз жұмыс істесе; RTO тәжірибемен өлшенеді.
