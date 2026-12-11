OpenRTM-aist-Python はデュアルライセンスのオープンソースのRTミドルウエアです。  

OpenRTM の設定、ビルド、インストールおよび RTコンポーネントの作成を行う前に、  
以下の文書をよくお読みください。

files:  
README      - このファイルの英語版  
README.jp   - このファイル  
COPYRIGHT   - 著作権表示およびライセンスについて  
COPYING.LIB - LGPL (GNU劣等一般公衆利用許諾契約書)  
INSTALL     - インストール手順(英語版)  
INSTALL.jp  - インストール手順  

このプロジェクトは、[コントリビュータ行動規範](.github/CODE_OF_CONDUCT.md)を遵守します。  
受け入れられない振る舞いがあれば n-ando@aist.go.jp まで報告してください。  

# ORB の選択  
OpenRTM-aist-Python は既定で omniORBpy を使います。IDL ファイルの Python
スタブはビルド時に `omniidl -bpython` で生成します。`omniORB` の Python API
を提供する別の CORBA ORB で、omniidl と同じオプション（`-bpython -I -C`）を
受け付ける IDL コンパイラを持つものは、環境変数 `OPENRTM_IDL_COMPILER` で
そのコンパイラを指定して使えます。例えば [rustorb](https://rustorb.github.io/) では:

```sh
pip install "rustorb>=0.9.0" "rustorb-omniorb-compat>=0.9.0" rustorb-idl \
    setuptools wheel setuptools_scm \
    "RTM-Python-build-idl@git+https://github.com/OpenRTM/RTM-Python-build-idl"
OPENRTM_IDL_COMPILER=rustorb-idl pip install --no-build-isolation .
```

`--no-build-isolation` は、今の環境に入っている IDL コンパイラをビルドから
使うためのものです。

# ドキュメントとIssueトラック  
- [Official Site](http://openrtm.org)
- [Issue Tracking](https://github.com/OpenRTM/OpenRTM-aist-Python/issues)

# 貢献方法  
[the contlibute guideline](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute)をお読みください.

- [バグ報告](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#バグ報告)
- [機能追加の提案](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#機能追加の提案)
- [問い合わせ](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#問い合わせ)
- [Pull Request](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#pull-request)
