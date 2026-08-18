# Deploy SmartCharging lên AWS

Tài liệu này mô tả trạng thái triển khai thực tế và hai cách deploy backend:

1. **Luồng hiện tại:** build trực tiếp trên EC2 và redeploy thủ công qua AWS
   Systems Manager (SSM). Dùng khi GitHub Actions hoặc repository settings của
   organization bị khóa.
2. **Luồng CI/CD dự kiến:** GitHub Actions dùng OIDC, ECR và SSM. Dùng lại khi
   GitHub Actions hoạt động và có quyền cấu hình repository/environment.

Frontend được build bởi AWS Amplify. Amplify Build chạy trên hạ tầng AWS, không
dùng quota GitHub Actions; chỉ cần Amplify GitHub App đọc được repository.

## 1. Kiến trúc và địa chỉ production

```text
Browser
  -> https://smartcharging.me
  -> https://app.smartcharging.me
       AWS Amplify Hosting / Next.js
       -> https://api.smartcharging.me/api/v1
            Caddy TLS trên EC2 t4g.micro
            -> FastAPI, một Uvicorn worker
                 -> RDS PostgreSQL 17, private, Single-AZ
```

| Thành phần | Cấu hình hiện tại/đề xuất |
|---|---|
| Region | `ap-southeast-1` |
| Frontend | AWS Amplify Hosting |
| Backend | EC2 Amazon Linux 2023 ARM64, `t4g.micro` |
| Reverse proxy | Caddy, TLS cho `api.smartcharging.me` |
| Database | RDS PostgreSQL 17, `db.t4g.micro`, Single-AZ, 20 GiB |
| DNS | Namecheap BasicDNS |
| Root frontend | `https://smartcharging.me` |
| Frontend subdomain | `https://app.smartcharging.me` |
| Backend | `https://api.smartcharging.me` |

Backend chỉ chạy một Uvicorn worker vì mỗi process hiện khởi tạo worker nền
chu kỳ 5 giây. Không tăng `--workers` trước khi tách scheduler hoặc bổ sung
leader election.

## 2. Chi phí và giới hạn

| Thành phần | Trong Free Tier/credit | Sau ưu đãi, ước tính |
|---|---:|---:|
| EC2 `t4g.micro` + gp3 | trừ allowance/credit | khoảng $6–8/tháng |
| Public IPv4 | tùy chương trình credit | khoảng $3.65/tháng |
| RDS `db.t4g.micro` 20 GiB | trừ allowance/credit | khoảng $14–20/tháng |
| Amplify traffic demo | thường trong allowance | thường dưới $1–3 |
| ECR/CloudWatch | rất thấp | khoảng $0.10–1 |

Mục tiêu `$15/tháng` chỉ khả thi khi còn Free Tier/promotional credit. Sau ưu
đãi, EC2 + RDS chạy 24/7 thường vượt `$25/tháng`. Thiết lập AWS Budget ở `$10`
và `$15`. Không tạo NAT Gateway, Load Balancer, RDS Multi-AZ hoặc Amplify WAF
cho môi trường demo.

## 3. Network, RDS và IAM

### Security groups

EC2 inbound:

| Protocol | Port | Source |
|---|---:|---|
| TCP | 80 | `0.0.0.0/0` |
| TCP | 443 | `0.0.0.0/0` |

Không mở 8000. Không cần mở 22 nếu quản trị qua SSM. RDS chỉ mở TCP 5432 với
source là security group của EC2; không bật publicly accessible.

### RDS PostgreSQL

- PostgreSQL 17, `db.t4g.micro`, Single-AZ.
- 20 GiB General Purpose SSD; database ban đầu `ev_charging`.
- Private, cùng VPC với EC2; backup retention 1 ngày cho demo.
- Tắt Performance Insights/Enhanced Monitoring trả phí.

Endpoint lấy tại:

```text
RDS → Databases → smartcharging-db → Connectivity & security → Endpoint
```

```dotenv
DATABASE_URL=postgresql+psycopg://ev_admin:URL_ENCODED_PASSWORD@RDS_ENDPOINT:5432/ev_charging
```

Password chứa `@`, `#`, `/`, `:`, `%` phải URL-encode. Container tự chạy
`alembic upgrade head` trước Uvicorn.

### IAM và SSM

EC2 role `smartcharging-ec2-role` có trust cho `ec2.amazonaws.com`, policy
`AmazonSSMManagedInstanceCore` và quyền ECR read nếu bật lại CI/CD. Gắn role:

```text
EC2 → Instances → chọn instance
→ Actions → Security → Modify IAM role
```

Kiểm tra:

```bash
aws sts get-caller-identity
sudo systemctl status amazon-ssm-agent --no-pager
```

Không cấp quyền quản trị Amplify/Route 53 cho EC2 role. Thao tác quản trị AWS
account chạy trong AWS CloudShell hoặc bằng IAM admin.

## 4. Namecheap DNS cho `smartcharging.me`

Mở:

```text
Namecheap → Domain List → smartcharging.me → Manage
→ Nameservers: Namecheap BasicDNS
→ Advanced DNS → Host Records
```

### Backend `api.smartcharging.me`

Gắn Elastic IP/public IPv4 ổn định cho EC2 rồi tạo:

| Type | Host | Value | TTL |
|---|---|---|---|
| A Record | `api` | Elastic IP của EC2 | Automatic |

Trong backend:

```dotenv
BACKEND_DOMAIN=api.smartcharging.me
```

Caddy tự xin/gia hạn Let's Encrypt khi DNS đúng và port 80/443 mở.

### Amplify custom domain

Trong Amplify:

```text
Hosting → Custom domains → Add domain
Domain: smartcharging.me
DNS: Manual configuration
Certificate: Amplify managed certificate
```

Map cả hai hostname vào branch production:

```text
smartcharging.me     → main
app.smartcharging.me → main
```

Không chọn `Create hosted zone on Route 53`. Copy target bằng nút copy của
Amplify, không gõ thủ công. Tạo tại Namecheap:

| Type Namecheap | Host | Value |
|---|---|---|
| CNAME | chuỗi `_validation`, không kèm `.smartcharging.me` | target `*.acm-validations.aws` do Amplify cấp |
| CNAME | `app` | CloudFront hostname do Amplify cấp |
| ALIAS | `@` | cùng CloudFront hostname do Amplify cấp |

Giữ CNAME ACM validation để certificate tự gia hạn. Không thêm `https://`.

### Xóa GitHub Pages DNS cũ

Root không được còn các A record:

```text
185.199.108.153
185.199.109.153
185.199.110.153
185.199.111.153
```

Xóa cả AAAA dạng `2606:50c0:...`, CNAME `*.github.io` hoặc URL Redirect có
Host `@`. Root chỉ dùng ALIAS CloudFront. Không xóa `api`, CNAME ACM validation,
MX/TXT email hoặc CNAME `app`.

### Kiểm tra DNS và SSL

```bash
dig +short smartcharging.me
dig CNAME app.smartcharging.me +short
dig CNAME _VALIDATION.smartcharging.me +short
```

Root không còn trả IP GitHub Pages. Certificate Amplify phải chứa cả
`DNS:smartcharging.me` và `DNS:*.smartcharging.me`:

```bash
echo | openssl s_client \
  -connect smartcharging.me:443 \
  -servername smartcharging.me 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates -ext subjectAltName
```

API dùng certificate Let's Encrypt riêng cho `DNS:api.smartcharging.me`.

## 5. Bootstrap EC2 lần đầu

Vào EC2 bằng SSM, cài Git/GitHub CLI nếu cần, rồi đăng nhập device flow:

```bash
sudo dnf install -y git
sudo dnf install -y 'dnf-command(config-manager)'
sudo dnf config-manager --add-repo https://cli.github.com/packages/rpm/gh-cli.repo
sudo dnf install -y gh
gh auth login
```

Clone vào thư mục ổn định:

```bash
cd "$HOME"
gh repo clone AI20K-Build-Phase-Cohort-3/P-036
cd P-036
git checkout main
sudo bash deploy/bootstrap-amazon-linux.sh
```

Nếu production chạy từ `develop`, checkout đúng branch. Bootstrap cài Docker,
Docker Compose v2 cho ARM64/x86_64 và copy cấu hình vào `/opt/smartcharging`.
Nó không ghi đè `.env` đã tồn tại.

```bash
sudo docker version
sudo docker compose version
sudo ls -la /opt/smartcharging
```

## 6. Backend production environment

```bash
sudo nano /opt/smartcharging/.env
```

```dotenv
APP_ENV=production
APP_DEBUG=false

BACKEND_DOMAIN=api.smartcharging.me
BACKEND_IMAGE=smartcharging-backend:manual

DATABASE_URL=postgresql+psycopg://ev_admin:URL_ENCODED_PASSWORD@RDS_ENDPOINT:5432/ev_charging

OPENAI_API_KEY=YOUR_REAL_OPENAI_KEY
OPENAI_MODEL=gpt-4o-mini
OPENAI_TEMPERATURE=0
MAPBOX_API_KEY=YOUR_REAL_MAPBOX_PUBLIC_TOKEN

JWT_SECRET_KEY=YOUR_RANDOM_SECRET
ACCESS_TOKEN_EXPIRE_MINUTES=60
CORS_ORIGINS=https://smartcharging.me,https://app.smartcharging.me
```

```bash
openssl rand -hex 32
sudo chmod 600 /opt/smartcharging/.env
sudo chown root:root /opt/smartcharging/.env
```

Không commit `.env` production và không đặt OpenAI key, DB password hoặc JWT
secret trong Amplify/GitHub variables.

## 7. Luồng hiện tại: deploy backend thủ công

Luồng này không cần GitHub Actions, ECR hoặc repository settings.

### Tạo swap cho `t4g.micro`

```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
free -h
```

Chỉ tạo một lần. Muốn giữ sau reboot, thêm `/swapfile swap swap defaults 0 0`
vào `/etc/fstab`.

### Build và chạy lần đầu

```bash
cd "$HOME/P-036"
RELEASE_TAG=$(git rev-parse --short HEAD)
sudo docker build -t "smartcharging-backend:$RELEASE_TAG" .
sudo sed -i \
  "s|^BACKEND_IMAGE=.*|BACKEND_IMAGE=smartcharging-backend:$RELEASE_TAG|" \
  /opt/smartcharging/.env
sudo docker compose \
  --project-directory /opt/smartcharging \
  -f /opt/smartcharging/docker-compose.ec2.yml \
  up -d --force-recreate
```

## 8. Amplify frontend

Amplify hiện liên kết với repository riêng `P-036-deploy`, branch `main`, thay
vì repository organization `P-036`. Coi `P-036-deploy` là mirror chỉ phục vụ
deploy: phát triển và commit trong `P-036`, không sửa code trực tiếp trong
`P-036-deploy`.

Amplify bật monorepo với app root `frontend`. Environment variables:

```dotenv
AMPLIFY_MONOREPO_APP_ROOT=frontend
NEXT_PUBLIC_API_BASE_URL=https://api.smartcharging.me/api/v1
NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN=YOUR_PUBLIC_MAPBOX_TOKEN
```

Amplify đọc `amplify.yml`. Biến `NEXT_PUBLIC_*` được đóng vào JavaScript lúc
build; thay đổi biến cần redeploy frontend.

Thiết lập remote trên mỗi máy phát triển một lần. Thay `YOUR_USERNAME` bằng
GitHub username sở hữu `P-036-deploy`:

```bash
git remote -v
git remote add deploy https://github.com/YOUR_USERNAME/P-036-deploy.git
```

Nếu remote `deploy` đã tồn tại nhưng URL sai:

```bash
git remote set-url deploy https://github.com/YOUR_USERNAME/P-036-deploy.git
```

Amplify phải theo dõi `P-036-deploy/main`. Manual drag-and-drop không hỗ trợ
output Next.js SSR/standalone hiện tại.

## 9. Redeploy khi cập nhật code — luồng hiện tại

### Backend

Vào SSM, ghi lại image đang chạy để rollback:

```bash
sudo docker inspect --format '{{.Config.Image}}' smartcharging-backend
```

Pull code:

```bash
cd "$HOME/P-036"
gh auth status || gh auth login
git checkout main
git pull origin main
git log -1 --oneline
```

Nếu file trong `deploy/` thay đổi, cập nhật `/opt/smartcharging`:

```bash
sudo bash deploy/bootstrap-amazon-linux.sh
```

Tạo RDS snapshot trước migration lớn. Build image theo commit và deploy:

```bash
RELEASE_TAG=$(git rev-parse --short HEAD)
sudo docker build -t "smartcharging-backend:$RELEASE_TAG" .
sudo sed -i \
  "s|^BACKEND_IMAGE=.*|BACKEND_IMAGE=smartcharging-backend:$RELEASE_TAG|" \
  /opt/smartcharging/.env
sudo docker compose \
  --project-directory /opt/smartcharging \
  -f /opt/smartcharging/docker-compose.ec2.yml \
  up -d --force-recreate
```

Compose tự chạy Alembic migration trước Uvicorn.

### Frontend

Trên máy phát triển, commit vào repository chính trước:

```bash
git checkout main
git pull origin main
git add path/to/file
git commit -m "feat: describe the change"
git push origin main
```

Sau đó mirror đúng commit hiện tại sang branch Amplify đang theo dõi:

```bash
git push deploy HEAD:main
```

Luồng hoàn chỉnh:

```text
P-036/main → push deploy HEAD:main → P-036-deploy/main → Amplify build
```

Amplify Build độc lập với GitHub Actions. Theo dõi tại:

```text
AWS Console → Amplify → SmartCharging → Hosting → main → Deployments
```

Nếu thay đổi `NEXT_PUBLIC_*`, lưu biến trong Amplify rồi chọn **Redeploy this
version**, vì các biến này được đóng vào JavaScript lúc build. Có thể dùng nút
này để build lại cùng commit khi webhook không tự khởi chạy.

Nếu push báo repository có lịch sử khác, kiểm tra trước:

```bash
git fetch deploy
git log --oneline --graph --decorate --all -20
```

Không dùng `--force` ngay. Chỉ khi đã xác nhận `P-036-deploy` hoàn toàn là
mirror và không chứa commit cần giữ, đồng bộ bằng:

```bash
git push --force-with-lease deploy HEAD:main
```

Push frontend thường thực hiện trước bước SSM `git pull` của backend để cả hai
cùng chạy một commit. Sau khi Amplify báo **Deployed**, kiểm tra
`https://smartcharging.me` và `https://app.smartcharging.me`; dùng cửa sổ ẩn
danh hoặc hard refresh nếu trình duyệt còn cache bản cũ.

## 10. Rollback backend thủ công

```bash
sudo docker image ls smartcharging-backend
sudo sed -i \
  's|^BACKEND_IMAGE=.*|BACKEND_IMAGE=smartcharging-backend:OLD_COMMIT|' \
  /opt/smartcharging/.env
sudo docker compose \
  --project-directory /opt/smartcharging \
  -f /opt/smartcharging/docker-compose.ec2.yml \
  up -d --force-recreate
```

Rollback container không rollback database. Dùng RDS snapshot hoặc migration
ngược đã kiểm chứng nếu schema mới không tương thích. Chỉ dọn image/cache sau
khi bản mới ổn định:

```bash
sudo docker image prune -f
sudo docker builder prune -f
```

## 11. Luồng cũ/tương lai: GitHub Actions + ECR + SSM

Các file:

- `.github/workflows/ci.yml`
- `.github/workflows/deploy-backend.yml`
- `deploy/deploy.sh`

```text
push/PR
  -> CI backend + frontend
  -> merge main
  -> GitHub OIDC nhận AWS credentials tạm thời
  -> build image linux/arm64 và push ECR theo commit SHA
  -> SSM gọi /opt/smartcharging/deploy.sh
  -> EC2 pull image, migrate, restart, health check
```

### GitHub OIDC

Provider URL `https://token.actions.githubusercontent.com`, audience
`sts.amazonaws.com`. Trust policy giới hạn repository:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {
      "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
    },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com"
      },
      "StringLike": {
        "token.actions.githubusercontent.com:sub": "repo:AI20K-Build-Phase-Cohort-3/P-036:*"
      }
    }
  }]
}
```

Role cần quyền push đúng ECR repository và gửi/đọc SSM command đúng EC2.

### GitHub production environment

| Variable | Ví dụ |
|---|---|
| `AWS_REGION` | `ap-southeast-1` |
| `AWS_GITHUB_ROLE_ARN` | ARN OIDC deploy role |
| `ECR_REPOSITORY` | `smartcharging-backend` |
| `EC2_INSTANCE_ID` | EC2 instance ID |

Không đặt app secrets tại đây. Khi GitHub organization được khôi phục, chạy
`Deploy backend to EC2` bằng `workflow_dispatch`, xác minh thành công rồi mới
ngừng luồng build thủ công.

## 12. Kiểm tra sau mọi lần deploy

```bash
sudo docker compose \
  --project-directory /opt/smartcharging \
  -f /opt/smartcharging/docker-compose.ec2.yml ps
sudo docker compose \
  --project-directory /opt/smartcharging \
  -f /opt/smartcharging/docker-compose.ec2.yml \
  logs --tail=200 backend caddy
curl --fail https://api.smartcharging.me/health
curl --fail https://api.smartcharging.me/openapi.json
```

Kiểm tra thêm:

- Root/app có certificate Amazon hợp lệ và hiển thị Next.js.
- API có certificate Let's Encrypt hợp lệ.
- Register/login và role navigation.
- Chat SSE không bị buffer/ngắt sớm.
- Mapbox/routing hoạt động.
- Conversation/checkpoint còn sau khi restart backend.

## 13. Checklist vận hành

- AWS Budget `$10/$15`; không NAT Gateway/ALB/WAF.
- RDS private, chỉ mở 5432 từ EC2 security group.
- Snapshot RDS trước migration lớn; thử backup/restore.
- Giữ 2–3 backend image gần nhất để rollback.
- ECR lifecycle giữ 3 image nếu bật lại CI/CD.
- Tắt EC2 khi không demo; RDS stop tối đa 7 ngày rồi tự chạy lại.
- Xóa unattached EBS, snapshot cũ và public IPv4 không dùng.
- Theo dõi OpenAI và Mapbox riêng ngoài AWS Budget.
