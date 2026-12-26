# Deploying on a small Linux server (Azure for Students)

The server runs the same app without PyTorch: the embedding model runs with ONNX
Runtime (`EMBEDDING_BACKEND=onnx`, same vectors, about a quarter of the memory), so
it fits on a free 1 GB machine. Caddy provides HTTPS; the app runs as a service.

## 1. Make the bundle (on the computer that has the data)

```
python scripts/make_deploy_bundle.py      # -> rag-assistant-deploy.tgz
```

It contains the code, the knowledge-base folder, `.env` (with the LLM key: keep the
file private) and a consistent copy of `data/` (documents, passages, accounts, index).

## 2. Create the server (Azure Cloud Shell, Bash)

```
az group create -n rag-assistant -l centralindia
az vm create -g rag-assistant -n rag-assistant --image Ubuntu2404 \
  --size Standard_B2ats_v2 --admin-username azureuser --generate-ssh-keys \
  --public-ip-sku Standard --public-ip-address-dns-name dbuu-assistant \
  --os-disk-size-gb 64 --storage-sku Premium_LRS
az vm open-port -g rag-assistant -n rag-assistant --port 80,443 --priority 900
```

`Standard_B2ats_v2` (2 vCPU, 1 GB) is one of the VM sizes included free for 12 months
with Azure for Students. If the region is not allowed for the subscription, try
`southindia` or another region listed in the error message.

## 3. Install

Upload `rag-assistant-deploy.tgz` in Cloud Shell (**Manage files > Upload**), then:

```
HOST=dbuu-assistant.centralindia.cloudapp.azure.com
scp rag-assistant-deploy.tgz azureuser@$HOST:~
ssh azureuser@$HOST "tar xzf rag-assistant-deploy.tgz && cd rag-assistant && sudo bash deploy/setup.sh $HOST"
```

`deploy/setup.sh` adds 2 GB of swap, installs Python, Tesseract (OCR) and Caddy,
copies the app to `/opt/rag-assistant`, switches on the server settings
(`EMBEDDING_BACKEND=onnx`, `ALLOW_ADMIN_KEY_HEADER=false`, 5 questions per minute and
40 per day for each visitor), downloads the ONNX model and starts everything.
Open `https://$HOST`.

## Updating

Make a new bundle, upload it and run the same two commands. The code is replaced;
the server's `data/` and `.env` are kept.

## Useful commands (on the server)

```
sudo systemctl status rag-assistant      # is it running?
sudo journalctl -u rag-assistant -f      # live log
sudo nano /opt/rag-assistant/.env        # settings, then: sudo systemctl restart rag-assistant
free -m                                  # memory use
```
