# Amazon Linux 2 の旧セットアップ手順

旧環境の記録です。現在の構成は[本番運用・容量管理](../../operations/production-maintenance.md)を参照してください。

## 本番サーバーの初回セットアップ

Amazon Linux 2 (EC2 / Lightsail) での環境構築手順です。

```bash
# Docker インストール
sudo yum update -y
sudo amazon-linux-extras install docker
sudo service docker start
sudo usermod -a -G docker ec2-user

# Docker Compose インストール
sudo curl -L "https://github.com/docker/compose/releases/download/v2.11.2/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose

# Git インストール・リポジトリのクローン
sudo yum install git -y
git clone [project URL]
cd carbohydratepro
```

権限エラーが出る場合：

```bash
sudo usermod -aG docker ec2-user
newgrp docker
sudo systemctl restart docker
```

### スワップ領域の追加（メモリ 1GB 環境向け）

```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile

# 再起動後も有効にする
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# 確認
free -h
```
