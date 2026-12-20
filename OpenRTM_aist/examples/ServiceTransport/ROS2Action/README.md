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


## 共通化とRotateAbsolute

C++版参照: `e32f34a11f380ae2073e625741cd5c2126cd7c06`。
ActionSession、ActionProvider、ActionConsumerを共通化した。
Traitsはaction_type()、operation、valid_goal(value)、goal(action, value)、
feedback(message)、result(message)、valid_feedback(value)、valid_result(value)を定義する。
UUID、受理待ち、キャンセル、通知キュー、停止処理を再利用できる。
型・pair・endpointごとにSessionを区別する。Fibonacciの既存設定は維持する。

RotateAbsoluteTraitsはturtlesim/action/RotateAbsoluteに対応する。
要求theta、通知remaining、結果deltaはfloat32。thetaのNaNと無限大は拒否する。
ROS2RotateAbsoluteActionTransportInitで以下のキーを登録する。

- ros2_action:ROS2ActionInterop::RotateCommands
- ros2_action:ROS2ActionInterop::RotateNotifications

```bash
source /opt/ros/jazzy/setup.bash
omniidl -bpython RotateAbsoluteAction.idl
# 別端末で起動
ros2 run turtlesim turtlesim_node
python3 RotateAbsoluteActionDemo.py --endpoint /turtle1/rotate_absolute --theta 1.57
```

設定キーとライフサイクルはFibonacciと同じ。
rotate(theta)でUUIDを受け取り、cancel(goal_id)でキャンセルを要求する。
feedback(goal_id, remaining)、result(goal_id, status, delta)へ通知する。
GUIサンプルは実際のturtlesimを起動して使用する。


## RTCをROS2アクションサーバーとして公開する

C++版参照コミット: `119f6395e9ee1b5c455fc4cb92540e75efeb2acc`。
`FibonacciServerCommands`のProviderと`FibonacciNotifications`のConsumerをRTC側へ登録する。
前者のaccept(goal_id, order)で受理を判断し、cancel(goal_id)でキャンセルを判断する。
計算はRTCのワーカーなどで非同期に行い、後者のfeedback()/result()を呼ぶ。
accept()が戻る前の通知にも対応する。

`ROS2FibonacciActionServerTransportInit`で以下を登録する。

- ServiceProviderFactory: ros2_action_server:ROS2ActionInterop::FibonacciNotifications
- ServiceConsumerFactory: ros2_action_server:ROS2ActionInterop::FibonacciServerCommands

```text
service.interface_type: ros2_action_server
service.endpoint: /fibonacci
service.action_pair: unique-server-pair
```

要求／通知のpairとendpointを一致させる。クライアント側とは別のSessionを使う。
同じ型・pair・endpointの同じ役割の重複登録は拒否する。
1つのSessionで実行できるゴールは1件で、結果キャッシュは128件に制限する。
不明なUUIDの結果要求はstatus=0、実行中の結果要求は完了まで保留する。
ROS2のUUID・時刻・全ゴール指定のキャンセルに対応し、状態トピックも公開する。
resultの状態は4/5/6のみ、Fibonacciの通知列は47要素までとする。

停止時は新規受付を停止し、処理中の要求を待ち、未完了ゴールにRTC側のcancel()を呼ぶ。
保留中の結果要求にはstatus=6と空列を返し、応答送信が終わってから端点を解放する。
停止後のRTC通知はBAD_INV_ORDERとなる。同じ接続を再活性化できる。
RTCのaccept/cancelは有限時間で戻り、自分のポートを停止・切断しないこと。
RTC側の計算ワーカーはアプリケーションが管理し、終了時にstop/joinする。

```bash
source /opt/ros/jazzy/setup.bash
omniidl -bpython FibonacciAction.idl
python3 FibonacciActionServerDemo.py --endpoint /fibonacci --duration 60
# 別端末の通常のROS2環境で実行
ros2 action send_goal /fibonacci action_tutorials_interfaces/action/Fibonacci '{order: 5}' --feedback
```

サンプルはorder=6で中断、order=7で拒否を実演する。
Python版はrclpyで標準アクションサービス／トピックを作るため、C++版のFast DDS端点実装とは異なる。
サーバー用ServerSession/ServerProvider/ServerConsumerとTraitsで通信・状態管理と型変換を分離する。
