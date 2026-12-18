# ROS2 Fibonacciアクション

C++版PR [#1256](https://github.com/OpenRTM/OpenRTM-aist/pull/1256) の
`ROS2ActionInterop` IDLと同じ構成を使い、RTCから
`action_tutorials_interfaces/action/Fibonacci`サーバーを呼び出す。
任意のアクション型を動的に変換する機能ではない。

## 準備と実行

ROS2の`rclpy`と`action_tutorials_interfaces`、OpenRTM-aist-Python、
omniORBpyとPythonバックエンド付きomniidlが必要になる。
ROS2 Jazzy / Ubuntu 24.04では、ROS2環境をsourceしてからこのディレクトリで実行する。

```bash
source /opt/ros/jazzy/setup.bash
omniidl -bpython FibonacciAction.idl
# 別の端末でアクションサーバーを起動する
ros2 run action_tutorials_py fibonacci_action_server
# この端末からRTCの要求Consumer / 通知Providerを動かす
python3 FibonacciActionDemo.py --endpoint /fibonacci --order 10
# キャンセルの例
python3 FibonacciActionDemo.py --order 30 --cancel-after 1
```

生成されたIDLスタブと、このディレクトリをPythonの検索パスに含める。
Managerからは`ROS2FibonacciActionTransport.py`をロードし、
`ROS2FibonacciActionTransportInit`で以下のファクトリーを登録する。

- ServiceProviderFactory: `ros2_action:ROS2ActionInterop::FibonacciCommands`
- ServiceConsumerFactory: `ros2_action:ROS2ActionInterop::FibonacciNotifications`

RTCはCorbaPortへCommandsのConsumerとNotificationsのProviderを登録し、
通常の`connect()`を呼ぶ。外部ROS2エンドポイントに接続する場合は
ConnectorProfileのportsを空配列にできる。

```text
service.interface_type: ros2_action
service.endpoint: /fibonacci
service.action_pair: unique-pair-id
service.timeout_ms: 5000
```

`service.endpoint`は絶対ROS2アクション名とする。`service.action_pair`は空にせず、
同一プロセス内の接続ごとに一意にする。要求側と通知側のpairとendpointは一致させる。
同じpairとendpointで要求側または通知側を重複登録すると接続に失敗する。
複数インスタンスの接続では既存の`service.consumer.<instance>.*` /
`service.provider.<instance>.*`でも設定を指定できる。
タイムアウトは1～60000ミリ秒で、ゴール受理とキャンセル受理の応答待ちに使う。
実行全体の期限ではない。

## 操作と通知

- `send_goal(order)`は受理まで待ち、32桁の16進UUID文字列を返す。
  orderは1～46。通知Providerの活性化前は`CORBA.BAD_INV_ORDER`となる。
  同じペアで未完了のゴールがある間は`CORBA.TRANSIENT`となる。
- `cancel(goal_id)`はキャンセルの受理をboolで返す。未知／完了済みのUUIDはfalse。
  キャンセル完了は`result()`のstatus=5で確認する。
- `feedback(goal_id, partial_sequence)`と`result(goal_id, status, values)`は
  専用通知スレッドからRTCのProviderを呼ぶ。受信列の上限は47要素。
  resultのstatusはROS2の値を維持する（成功4、キャンセル5、中断6、不明0）。

通知は`send_goal()`が戻る前に届く場合もあるため、UUIDで対応付ける。
未接続サーバーは`CORBA.TRANSIENT`、受理応答の期限切れは`CORBA.TIMEOUT`、
不正なorderまたはサーバーのゴール拒否は`CORBA.BAD_PARAM`、
ROS2クライアント操作の失敗は`CORBA.COMM_FAILURE`になる。
結果受信／RTC通知の非同期エラーはPythonのloggingへ記録する。

## 停止と併用

deactivate/disconnectでは新しい要求と通知を止め、未処理の通知を捨て、
実行中のRTC通知が戻るまで待つ。deactivateした同じ接続は再activateできる。
切断後にRTC通知は発生しない。実行中ゴールには応答を待たないキャンセルを試みるが、
サーバー側の停止完了は保証しない。停止完了の確認が必要なら、
切断前に明示的にcancelし、status=5の結果を待つ。
通知処理は有限時間で戻る必要があり、自分のポートの停止・切断を呼ばない。
アプリケーションの要求ループはManager終了前に止める。

Python版は既存ROS2サービスアダプターと同じrclpyノード、executor、Contextを共有する。
既存ROS2Transportが先に初期化されていればそのdefault Contextを借用し、
サービス／アクションが先なら専用Contextを作る。最後の利用者だけが所有リソースを解放する。
アクションだけを切断しても、トピックとサービスの通信は継続する。
C++版のFast DDS端点実装とは異なるが、IDL・設定・RTC側の操作は共通になる。
