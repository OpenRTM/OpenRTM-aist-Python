# サービスポートの通信アダプター

この実装は [C++版PR #1256](https://github.com/OpenRTM/OpenRTM-aist/pull/1256)
（参照コミット `fa7851bbcd024194064967a470dba059d43ad81c`）をPython版へ移植したもの。
既存RTCのIDLとCorbaConsumerを維持して、要求・応答型ミドルウェアとの橋渡しを追加する。

## 構成と互換性

| RTC側 | 接続時に生成するもの | ファクトリ |
|---|---|---|
| Consumer | ローカルCORBA Servantと外部クライアント | `ServiceProviderFactory` |
| Provider | RTCの参照を保持する外部サーバー | `ServiceConsumerFactory` |

`ServiceProvider`、`ServiceConsumer`は本体の拡張インターフェース、
`ServiceProviderBase`、`ServiceConsumerBase`はPOA登録と型付き参照保持の共通実装である。
Python版ではManagerの既存POAを使用し、参照の所有権はPythonの参照カウントで管理する。

通常の複数ポート間接続は従来どおりCORBA参照を直接関連付け、アダプターを生成しない。
相手ポートを指定しない接続で通信方式を選択したときに限り、ファクトリを使用する。
設定と登録だけでは通信端点を作らない。

## 選択と接続

```python
import OpenRTM_aist as rtm
import RTC

port.registerConsumer('echo', 'Interop::EchoService', consumer)
options = rtm.Properties()
options.setProperty('service.endpoint', 'remote_echo')
port.setConsumerInterface('echo', 'Interop::EchoService', 'loopback', options)

code, connector = port.connect(RTC.ConnectorProfile('external', '', [], []))
if code == RTC.RTC_OK:
    try:
        print(consumer._ptr().echo('hello'))
    finally:
        port.disconnect(connector.connector_id)
```

Provider側は`setProviderInterface()`を使用する。`getConsumerInterface()`と
`getProviderInterface()`は保存された通信方式を返し、未登録の組み合わせには空文字を返す。
接続中の設定変更、未登録のインターフェース、空の通信方式は`False`となる。
ファクトリの存在とCORBAの型は接続時に検証する。

`port.init(options)`でも共通設定を保存できる。優先順位は次のとおり。

1. ポート共通設定と、その役割・インスタンス別設定
2. `setConsumerInterface()`／`setProviderInterface()`で保存した設定
3. ConnectorProfileのpropertiesと、その役割・インスタンス別設定

```text
service.interface_type: corba
service.consumer.echo.interface_type: loopback
service.consumer.echo.endpoint: remote_echo
service.provider.echo.interface_type: another_transport
service.provider.echo.endpoint: local_echo
```

コネクタへ渡す設定は`rtm.NVUtil.copyFromProperties(connector.properties, options)`で作れる。
`ports=[]`は接続時に自ポート1件へ補完される。自ポートだけを指定してもよい。
2件以上のポートを指定した接続には通信アダプター設定を適用しない。

ファクトリは`通信方式:登録type_name`のキーを先に検索し、未登録なら通信方式だけを検索する。
アダプターには`service.type_name`と`service.instance_name`も渡される。
`corba`は標準方式であり、RTC Consumerに`service.endpoint`としてIOR等を渡す場合も使用できる。
通常のCORBA接続へ戻すときは、通信方式を`corba`にし、endpointも空にする。

## ライフサイクル

- 接続時に生成・初期化・型の照合を行う。稼働中ポートでは外部受付も開始する。
- 停止中ポートへの接続では、`activateInterfaces()`まで外部受付を開始しない。
- `deactivateInterfaces()`は外部要求を止め、処理中要求の終了後にRTC Servantを停止する。
  コネクタとアダプターは残り、再度activateできる。
- 切断時は外部受付を停止して処理完了を待ち、RTC Consumerの参照を接続前の状態へ戻し、
  生成物を破棄する。元の参照がなければnilへ戻す。
- 生成・初期化・型照合・接続時の受付開始に失敗した場合も、作成済み資源を解放する。
- `disconnect_all()`とポートのデストラクターでも後始末する。
- Consumer参照の上書きを防ぐため、アダプター接続と他の接続の併用は拒否する。
  独立したコネクタが必要な場合は、ポートを分ける。

登録、設定、接続、切断、起動、停止は呼び出し側で直列化する。切断や参照変更の前に
RTC側の呼び出しを停止する。アダプターのコールバックから同じポートのライフサイクルAPIへ
再入しない。処理中呼び出しを横取りするホットスワップ機構ではない。

## 独自アダプター

`ServiceProvider`は`init(properties)`、`getObject()`、`shutdown()`を実装する。
`ServiceConsumer`は`init(target, properties)`、`activate()`、`deactivate()`、`shutdown()`を実装する。
設定オブジェクトを保持する場合は`rtm.Properties(prop=properties)`でコピーする。

```python
def MyServiceTransportInit(manager):
    rtm.ServiceProviderFactory.instance().addFactory('mytransport:MyType', MyProvider)
    rtm.ServiceConsumerFactory.instance().addFactory('mytransport:MyType', MyConsumer)
```

通常のManager.load／manager.modules.preloadで初期化関数を呼び出せる。
`addFactory(key, creator, destructor=None)`で独自の破棄関数も指定できる。
未指定の`deleteObject()`は`shutdown()`を呼ぶ。shutdownは初期化途中でも呼べること、
繰り返し呼び出せること、例外を送出しないことが必要である。
Portからはshutdown後にfactoryのdeleteObjectを呼ぶため、冪等性を保つ。
Providerは外部呼び出しを止めてから基底shutdown、Consumerはdeactivateで外部要求を止め、
処理中要求の終了を待つ。モジュールを解放する前に接続とファクトリ登録を解除する。

## サンプルのIDL生成

新しいサンプルのStubは、使用するディレクトリで生成する。
本体・omniORBpy・omniidlと、OpenRTMの通常のPythonパス設定が必要となる。

```bash
cd Simple
omniidl -bpython ServiceInterop.idl
python3 SimpleServiceDemo.py

cd ../Minimal
omniidl -bpython MinimalEcho.idl
python3 MinimalServiceDemo.py
```

`Simple`は実際のネットワークを使用しないLoopback要求・応答アダプターである。
`loopback:Interop::EchoService`と`loopback_alt:Interop::EchoService`を登録する。
同じendpointを指定した生成Providerと生成Consumerを接続して使用する。
切断では新規受付を停止し、実行中呼び出しが終了するまで待つ。

`Minimal`は外部サービスなしで文字列を返すローカルProviderと、
RTCのechoを周期的に呼ぶConsumerの最小実装である。
キーは`minimal:Minimal::EchoService`、周期は`service.interval_ms`（既定500、範囲1～60000）で指定する。

## ROS2

`ROS2`ディレクトリで`AddTwoInts.idl`と`StandardServices.idl`を生成する。
そのディレクトリをPythonの検索パスに追加し、ROS2環境をsourceして、
`rclpy`、`example_interfaces`、`std_srvs`を利用可能にする。

- `ROS2AddTwoIntsServiceTransportInit()`：`ros2:ROS2Interop::AddTwoIntsService`
- `ROS2StandardServiceTransportInit()`：`ros2:ROS2Interop::SetBoolService`と`ros2:ROS2Interop::TriggerService`
- 本体ext内の`ROS2ServiceTransportInit()`は上記すべてを登録する。

endpointはROS2サービス名、`service.timeout_ms`はクライアントのタイムアウト
（既定5000、範囲1～60000）である。接続先が見つからなければ`CORBA.TRANSIENT`、
応答期限切れは`CORBA.TIMEOUT`になる。整数はIDLのsigned 64-bitを維持する。

Python版はC++版のFast DDS固有コードを持たないため、サービスもrclpyを利用する。
サービス用の共有ノードと複数スレッドexecutorを使い、既存ROSコンテキストがあれば共有する。
既存のコンテキストは解放せず、独自に作成したコンテキストだけを終了する。
既存データポートのROS2Serializer／ROS2TopicManager経路は変更しない。

## ORiN2 / COBOTTA

`ORiN2/OrinArmServiceTransport.py`の初期化関数は
`orin2:JARA_ARM::ManipulatorCommonInterface_Common`と
`orin2:JARA_ARM::ManipulatorCommonInterface_Middle`をProvider側へ登録する。
CommonとMiddleは接続先・ロボットが同じなら同一のセッションを共有する。

```text
service.interface_type: orin2
service.orin.backend: mock
service.orin.robot: Arm
service.orin.allow_motion: false
```

`mock`はWindowsとLinuxで動作する。`cao`はWindows、ORiN2 CAO、DENSO RC8プロバイダー、
pywin32を必要とする。接続先は`service.orin.server`または
`service.orin.project`（絶対Windowsパスの.wpj）のどちらか一方を指定する。

allow_motionの既定値はfalseであり、trueを明示しなければサーボ投入・速度設定・移動を拒否する。
移動にはセッションからのサーボ投入と0より大きい速度設定も必要である。
COMの生成・操作・解放を専用ワーカーに集約し、共有セッションの最後の利用者が切断した時に
制御権と接続を解放する。
pywin32の初回importにはCOM初期化の副作用があるため、依存ライブラリはワーカー作成前にロードする。
CAOオブジェクト自体はワーカー上のMTAで生成する。
初期化方式については[pywin32のCoInitializeEx仕様](https://timgolden.me.uk/pywin32-docs/pythoncom__CoInitializeEx_meth.html)を参照する。

サーボ、関節位置取得、関節の絶対／相対PTP、関節／直交速度、停止、ホーム位置、
手先絶対PTP／直線移動に対応する。関節の単位はrad、手先位置はmで、CAO境界で度・mmへ変換する。
手先操作ではWork0／Tool0を要求し、座標系を自動変更しない。
未対応操作は`NOT_IMPLEMENTED`、未接続・模擬運動学の制約は`STATUS_ERR`、
サーボ未投入は`NOT_SV_ON_ERR`、不正値は`VALUE_ERR`へ変換する。
モックは移動端点だけを模擬し、関節移動後の順運動学・手先移動後の逆運動学は提供しない。

この移植の自動テストはモックとCOM APIのテスト用オブジェクトを使用し、実機への接続・移動は行わない。

## ROS2アクション

C++版PR #1256のアクション追加（参照コミット
`332864b9c365e71b6a7e288d4d8c5b63b05ebd23`）に対応する。
`ROS2Action`のFibonacciアクションは、Commands ConsumerとNotifications Providerを
同じCorbaPortへ登録し、`service.interface_type: ros2_action`で接続する。
ゴール送信・キャンセルと、非同期のフィードバック・結果通知を扱う。
ROS2サービスと実行環境を共有し、ROS2Transportのトピック通信と併用できる。
詳細と実行例は[ROS2Action/README.md](ROS2Action/README.md)を参照する。
