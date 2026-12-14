[![Static Code Analysis](https://github.com/OpenRTM/OpenRTM-aist-Python/actions/workflows/static_code_analysis.yaml/badge.svg)](https://github.com/OpenRTM/OpenRTM-aist-Python/actions/workflows/static_code_analysis.yaml)

OpenRTM-aist-Python is a dual-licensed, open-source RT middleware.

Carefully read the following files before you configure, build, install  
OpenRTM and develop RT-Components.

files:  
README      - This file  
README.jp   - Japanese Version of This file  
COPYRIGHT   - Copyright Notice and License Information  
COPYING.LIB - LGPL Terms and Conditions  
INSTALL     - Installation Instructions  
INSTALL.jp  - Installation Instructions (Japanese)  

This project adheres to the Contributor Covenant [code of conduct](.github/CODE_OF_CONDUCT.md).   
Please report unacceptable behavior to n-ando@aist.go.jp .

# Choosing the ORB
OpenRTM-aist-Python uses omniORBpy by default. The Python stubs of the
IDL files are generated at build time by `omniidl -bpython`. Another CORBA
ORB that provides the `omniORB` Python API and an IDL compiler that accepts
omniidl's options (`-bpython -I -C`) can be used by choosing that compiler
with the environment variable `OPENRTM_IDL_COMPILER`. For example, with
[rustorb](https://rustorb.github.io/):

```sh
pip install "rustorb>=0.9.0" "rustorb-omniorb-compat>=0.9.0" rustorb-idl \
    setuptools wheel setuptools_scm \
    "RTM-Python-build-idl@git+https://github.com/OpenRTM/RTM-Python-build-idl"
OPENRTM_IDL_COMPILER=rustorb-idl pip install --no-build-isolation .
```

`--no-build-isolation` lets the build run an IDL compiler installed in the
current environment.

# Resources
- [Official Site](http://openrtm.org)
- [Issue Tracking](https://github.com/OpenRTM/OpenRTM-aist-Python/issues)

# How To Contribute
Please read [the contlibute guideline](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute).

- [Bug Report](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#バグ報告)
- [Feature Request](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#機能追加の提案)
- [Inquiry](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#問い合わせ)
- [Pull Request](https://github.com/OpenRTM/OpenRTM-aist-Python/wiki/How-to-Contribute#pull-request)
