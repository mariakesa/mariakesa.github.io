"""Diagnostic BEATs linear probe: frozen pretrained encoder, trainable classification head, existing train/val/test CSVs."""
import argparse
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import soundfile as sf
import torch
import torchaudio
from torch import nn
from torch.utils.data import Dataset, DataLoader
from torch.nn.utils.rnn import pad_sequence
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix, ConfusionMatrixDisplay, classification_report
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from huggingface_hub import hf_hub_download
from tqdm import tqdm

CLASSES = ['External Noise', 'QueenBee Absent', 'QueenBee Present']
ROOT = Path('/run/media/maria/notsudata/BeesKaggle/archive(5)')
SR = 16000


def finite(x, name, paths):
    if not torch.isfinite(x).all().item():
        raise FloatingPointError(f'Non-finite {name}; batch files: {paths}')


class AudioDataset(Dataset):
    def __init__(self, df):
        self.df = df.reset_index(drop=True)

    def __len__(self):
        return len(self.df)

    def __getitem__(self, i):
        row = self.df.iloc[i]
        path = row.filename
        audio, sr = sf.read(path, dtype='float32', always_2d=True)
        x = torch.from_numpy(audio.mean(axis=1))
        if sr != SR:
            x = torchaudio.functional.resample(x, sr, SR)
        finite(x, 'resampled audio', [path])
        if x.numel() < 2800:
            raise ValueError(f'Too short after resampling: {x.numel()} samples at {SR} Hz')
        rms = x.square().mean().sqrt().item()
        if rms < 1e-8:
            raise ValueError(f'Silent after mono conversion/resampling: RMS={rms:.3g}')
        return x, CLASSES.index(row.category), path


def collate(batch):
    xs, ys, paths = zip(*batch)
    lengths = torch.tensor([len(x) for x in xs])
    x = pad_sequence(xs, batch_first=True)
    mask = torch.arange(x.shape[1])[None, :] >= lengths[:, None]
    return x, mask, torch.tensor(ys), paths


class BeeATs(nn.Module):
    def __init__(self, encoder):
        super().__init__()
        self.encoder = encoder
        self.encoder.requires_grad_(False)
        self.encoder.eval()
        self.head = nn.Linear(encoder.cfg.encoder_embed_dim, len(CLASSES))

    def train(self, mode=True):
        super().train(mode)
        self.encoder.eval()  # model.train() must never enable encoder dropout
        return self

    def forward(self, x, mask, paths):
        with torch.no_grad():
            z, pm = self.encoder.extract_features(x, padding_mask=mask)
            finite(z, 'encoder features', paths)
            if pm is None:
                pooled = z.mean(dim=1)
            else:
                counts = (~pm).sum(dim=1, keepdim=True)
                if (counts == 0).any():
                    raise ValueError(f'All tokens masked: {paths}')
                pooled = z.masked_fill(pm.unsqueeze(-1), 0).sum(dim=1) / counts
            finite(pooled, 'pooled features', paths)
        logits = self.head(pooled)
        finite(logits, 'logits', paths)
        return logits


def load_encoder(out, checkpoint):
    repo = out / 'unilm'
    if not (repo / 'beats' / 'BEATs.py').exists():
        subprocess.run(['git', 'clone', '--depth', '1', '--filter=blob:none', '--sparse', 'https://github.com/microsoft/unilm.git', str(repo)], check=True)
        subprocess.run(['git', '-C', str(repo), 'sparse-checkout', 'set', 'beats'], check=True)
    sys.path.insert(0, str(repo / 'beats'))
    from BEATs import BEATs, BEATsConfig
    if checkpoint is None:
        checkpoint = hf_hub_download(repo_id='Bencr/beats-checkpoints', repo_type='dataset', filename='BEATs_iter3_plus_AS2M.pt')
    print('Pretrained checkpoint:', checkpoint, flush=True)
    ck = torch.load(checkpoint, map_location='cpu', weights_only=True)
    cfg = BEATsConfig(ck['cfg'])
    encoder = BEATs(cfg)
    encoder.load_state_dict(ck['model'], strict=True)
    encoder.predictor = None  # return token embeddings, not AudioSet probabilities
    encoder.cfg.finetuned_model = False
    return encoder


def run_epoch(model, loader, device, optimizer=None, title='Validation'):
    train = optimizer is not None
    model.train(train)
    total = 0.0
    y_true, y_pred, filenames = [], [], []
    bar = tqdm(loader, desc=title, file=sys.stdout, mininterval=1)
    for step, (x, mask, y, paths) in enumerate(bar, 1):
        x, mask, y = x.to(device), mask.to(device), y.to(device)
        finite(x, 'input batch', paths)
        if train:
            optimizer.zero_grad(set_to_none=True)
        with torch.set_grad_enabled(train):
            logits = model(x, mask, paths)
            loss = nn.functional.cross_entropy(logits, y)
            finite(loss, 'cross entropy', paths)
            if train:
                loss.backward()
                try:
                    norm = nn.utils.clip_grad_norm_(model.head.parameters(), 1.0, error_if_nonfinite=True)
                except RuntimeError as e:
                    raise FloatingPointError(f'Invalid gradient at {title} step {step}: {paths}') from e
                if any(p.grad is not None for p in model.encoder.parameters()):
                    raise RuntimeError('Frozen encoder unexpectedly received gradients')
                optimizer.step()
                for name, param in model.head.named_parameters():
                    finite(param, f'updated head parameter {name}', paths)
        total += loss.item() * len(y)
        y_true.extend(y.cpu().tolist())
        y_pred.extend(logits.detach().argmax(1).cpu().tolist())
        filenames.extend(paths)
        stats = dict(loss=f'{loss.item():.4f}', avg=f'{total / len(y_true):.4f}', acc=f'{accuracy_score(y_true, y_pred):.3f}')
        if train:
            stats['grad'] = f'{norm.item():.3f}'
        if device.type == 'cuda':
            stats['VRAM_GB'] = f'{torch.cuda.max_memory_allocated()/2**30:.2f}'
        bar.set_postfix(stats, refresh=False)
        if step == 1 or step % 25 == 0:
            print(f'\n{title} step {step}/{len(loader)}: {stats}', flush=True)
    metrics = dict(loss=total/len(y_true), accuracy=accuracy_score(y_true,y_pred), f1=f1_score(y_true,y_pred,average='macro',labels=list(range(3)),zero_division=0))
    print(f'{title}: {metrics}', flush=True)
    return metrics, y_true, y_pred, filenames


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--splits', type=Path, default=ROOT/'out')
    p.add_argument('--data-dir', type=Path, default=ROOT/'Dataset')
    p.add_argument('--output', type=Path, default=ROOT/'out'/'head_only_run')
    p.add_argument('--checkpoint', type=Path)
    p.add_argument('--epochs', type=int, default=10)
    p.add_argument('--batch-size', type=int, default=8)
    p.add_argument('--workers', type=int, default=0)
    p.add_argument('--lr', type=float, default=1e-4, help='Classification head learning rate')
    p.add_argument('--patience', type=int, default=3)
    p.add_argument('--smoke-test', action='store_true', help='Run 2 training batches only; no test evaluation')
    args = p.parse_args()
    random.seed(42); np.random.seed(42); torch.manual_seed(42)
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print('Device:', torch.cuda.get_device_name(0) if device.type=='cuda' else 'CPU', '| FP32', flush=True)
    if args.smoke_test:
        args.output = args.output / 'smoke_test'
    args.output.mkdir(parents=True, exist_ok=True)
    splits = {}
    rejected = []
    for split in ('train','val','test'):
        df = pd.read_csv(args.splits / f'{split}.csv')
        df['filename'] = df.filename.map(lambda x: str((args.data_dir / x).resolve()))
        assert set(df.category) == set(CLASSES), f'Missing or unexpected classes in {split}'
        assert df.filename.is_unique, f'Duplicate filenames in {split}'
        for path in df.filename:
            if not Path(path).is_file(): raise FileNotFoundError(path)
        # Validate with the exact same preprocessing used during training.
        dataset = AudioDataset(df)
        keep = []
        for i in tqdm(range(len(dataset)), desc=f'Preflight {split}'):
            try:
                dataset[i]
            except (ValueError, FloatingPointError, sf.LibsndfileError) as exc:
                row = dataset.df.iloc[i]
                rejected.append({'split': split, 'filename': row.filename,
                                 'category': row.category, 'reason': str(exc)})
                print(f'\nRejected {split}: {row.filename}: {exc}', flush=True)
            else:
                keep.append(i)
        df = df.iloc[keep].reset_index(drop=True)
        assert set(df.category) == set(CLASSES), f'Class lost during preflight: {split}'
        splits[split] = df
        df.to_csv(args.output / f'{split}_used.csv',index=False)
        print(split, len(df), df.category.value_counts().to_dict(), flush=True)
    pd.DataFrame(rejected, columns=['split','filename','category','reason']).to_csv(args.output/'rejected_audio.csv', index=False)
    print(f'Preflight complete: {len(rejected)} rejected recordings. See rejected_audio.csv.', flush=True)
    for a,b in [('train','val'),('train','test'),('val','test')]:
        assert set(splits[a].filename).isdisjoint(splits[b].filename), f'Overlap: {a}, {b}'
    if args.smoke_test:
        splits['train'] = splits['train'].sample(n=min(len(splits['train']), 2*args.batch_size),random_state=42)
    loaders = {k:DataLoader(AudioDataset(v),batch_size=args.batch_size,shuffle=k=='train',num_workers=args.workers,collate_fn=collate,pin_memory=device.type=='cuda') for k,v in splits.items()}
    model = BeeATs(load_encoder(args.output,args.checkpoint)).to(device).float()
    for name,param in model.named_parameters(): finite(param, f'initial parameter {name}', [])
    optimizer = torch.optim.AdamW(model.head.parameters(), lr=args.lr, weight_decay=1e-4)
    assert not any(p.requires_grad for p in model.encoder.parameters())
    assert all(p.requires_grad for p in model.head.parameters())
    print('Frozen encoder parameters:', sum(p.numel() for p in model.encoder.parameters()), flush=True)
    print('Encoder training mode:', model.encoder.training, flush=True)
    print('Head learning rate:', args.lr, flush=True)
    print('Trainable parameters:',sum(p.numel() for p in model.parameters() if p.requires_grad),flush=True)
    if args.smoke_test:
        run_epoch(model,loaders['train'],device,optimizer,'Smoke test')
        print('Smoke test passed. No test data evaluated.')
        return
    best = float('inf'); stale = 0; history = []
    best_path = args.output/'best_model.pt'
    for epoch in range(1,args.epochs+1):
        tr,*_ = run_epoch(model,loaders['train'],device,optimizer,f'Epoch {epoch} train')
        va,*_ = run_epoch(model,loaders['val'],device,title=f'Epoch {epoch} val')
        history.append({'epoch':epoch,**{f'train_{k}':v for k,v in tr.items()},**{f'val_{k}':v for k,v in va.items()}})
        pd.DataFrame(history).to_csv(args.output/'history.csv',index=False)
        if va['loss'] < best:
            best=va['loss']; stale=0
            torch.save({'model':model.state_dict(),'encoder_config':vars(model.encoder.cfg),'classes':CLASSES,'training_mode':'head_only','epoch':epoch,'val_loss':best},best_path)
            print('Saved best checkpoint:',best_path,flush=True)
        else:
            stale+=1
            if stale>=args.patience: break
    ck=torch.load(best_path,map_location='cpu',weights_only=True)
    model.load_state_dict(ck['model'])
    print('Testing best epoch:',ck['epoch'],flush=True)
    metrics,y,pred,paths=run_epoch(model,loaders['test'],device,title='Held-out test')
    report=classification_report(y,pred,labels=list(range(3)),target_names=CLASSES,zero_division=0)
    print(report)
    (args.output/'test_report.txt').write_text(str(metrics)+'\n'+report)
    pd.DataFrame({'filename':paths,'true':[CLASSES[i] for i in y],'predicted':[CLASSES[i] for i in pred]}).to_csv(args.output/'test_predictions.csv',index=False)
    for normalization,suffix,fmt in [(None,'counts','d'),('true','normalized','.1%')]:
        cm=confusion_matrix(y,pred,labels=list(range(3)),normalize=normalization)
        fig,ax=plt.subplots(figsize=(8,7))
        ConfusionMatrixDisplay(cm,display_labels=CLASSES).plot(ax=ax,values_format=fmt,cmap='Blues',colorbar=False,xticks_rotation=25)
        ax.set_title('BeeATs frozen encoder — held-out test'); fig.tight_layout(); fig.savefig(args.output/f'confusion_{suffix}.png',dpi=180); plt.close(fig)

if __name__=='__main__':
    main()
