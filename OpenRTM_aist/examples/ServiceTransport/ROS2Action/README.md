# ROS2アクションの相互運用

C++版PR [#1256](https://github.com/OpenRTM/OpenRTM-aist/pull/1256) の
参照コミット`a254c60feb4ea53d62ab4c9357172c39c7a50358`に対応する。
Python版はrclpyを使い、サービス用ノード・executor・Contextを共有する。

## 両方向で共用するIDL

RTCがクライアント／サーバーのどちらでも同じ要求・通知インターフェースを使う。
UUIDはアダプター内部で生成・照合し、RTCへ渡さない。

| IDL | 操作 |
|---|---|
| FibonacciCommands | `boolean send_goal(in long order)`、`boolean cancel()` |
| FibonacciNotifications | `feedback(partial_sequence)`、`result(status, values)` |
| RotateCommands | `boolean rotate(in float theta)`、`boolean cancel()` |
| RotateNotifications | `feedback(remaining)`、`result(status, delta)` |

開始操作は処理を開始できた場合にtrueを返す。ゴール拒否や不正な値はfalseとなる。
クライアント側の未活性化、実行中ゴール、通信障害、受理応答の期限切れは従来どおりCORBA例外となる。
cancel()は現在の処理へのキャンセル要求の受付可否を返し、完了はresult()のstatus=5で確認する。
statusは成功4、キャンセル5、中断6である。Fibonacciの次数は1～46、通知列は47要素まで。
RotateAbsoluteのthetaは有限のfloat32値とする。

**以前のIDLとの互換性はない。** 両側のIDLスタブを再生成し、RTCの操作定義と呼び出しを更新する。
サーバー専用だったFibonacciServerCommandsは廃止し、FibonacciCommandsを使用する。

## ビルドと依存

ROS2のrclpy、action_tutorials_interfaces、omniORBpy、Pythonバックエンド付きomniidlを用意する。
RotateAbsoluteにはturtlesimも必要となる。このディレクトリで以下を実行する。

```bash
source /opt/ros/jazzy/setup.bash
omniidl -bpython FibonacciAction.idl
omniidl -bpython RotateAbsoluteAction.idl
```

生成物とこのディレクトリをPythonの検索パスへ含める。

## RTCから外部ROS2サーバーを呼ぶ

要求Consumerと通知Providerを同じCorbaPortへ登録する。
ROS2FibonacciActionTransportInitまたはROS2RotateAbsoluteActionTransportInitで以下を登録する。

- Provider: `ros2_action:ROS2ActionInterop::FibonacciCommands`
- Consumer: `ros2_action:ROS2ActionInterop::FibonacciNotifications`
- Provider: `ros2_action:ROS2ActionInterop::RotateCommands`
- Consumer: `ros2_action:ROS2ActionInterop::RotateNotifications`

```text
service.interface_type: ros2_action
service.endpoint: /fibonacci
service.action_pair: unique-client-pair
service.timeout_ms: 5000
```

```bash
# 別端末
ros2 run action_tutorials_py fibonacci_action_server
# RTC側サンプル
python3 FibonacciActionDemo.py --order 10
python3 FibonacciActionDemo.py --order 30 --cancel-after 1
# turtlesim_nodeを別端末で起動した場合
python3 RotateAbsoluteActionDemo.py --endpoint /turtle1/rotate_absolute --theta 1.57
```

通知は開始操作が戻る前に届く場合があるため、開始前に通知先を準備する。
1ペアで実行中の処理は1つであり、同じRTCの通知にUUIDを付けて並列実行を多重化することはできない。

## RTCをROS2サーバーとして公開する

FibonacciCommandsのProviderとFibonacciNotificationsのConsumerを登録する。
RTCのsend_goal(order)は非同期の計算を開始し、開始可否を返す。
cancel()は現在の計算の停止要求を受け付ける。計算ワーカーからfeedback()/result()で通知する。
ROS2FibonacciActionServerTransportInitで以下のキーを登録する。

- Provider: `ros2_action_server:ROS2ActionInterop::FibonacciNotifications`
- Consumer: `ros2_action_server:ROS2ActionInterop::FibonacciCommands`

```text
service.interface_type: ros2_action_server
service.endpoint: /fibonacci
service.action_pair: unique-server-pair
```

```bash
python3 FibonacciActionServerDemo.py --duration 60
# 別端末の通常のROS2環境
ros2 action send_goal /fibonacci action_tutorials_interfaces/action/Fibonacci '{order: 5}' --feedback
```

サンプルはorder=6で中断、order=7で拒否を実演する。
サーバーは結果を128件まで保持し、未知UUIDの結果要求へstatus=0を返す。
ROS2クライアントのUUID・時刻によるキャンセル選択はアダプターが処理する。

## 停止と共通処理

要求と通知のservice.action_pairと絶対ROS2名のservice.endpointを一致させる。
同一の型・役割・ペア・接続先の重複登録は拒否する。型別の設定には既存の
service.consumer.<instance>.*、service.provider.<instance>.*を使用できる。
timeout_msは1～60000ミリ秒であり、受理やキャンセルの待機上限であって実行全体の期限ではない。

クライアント側は停止時に受付と通知キューを止め、実行中RTC通知の終了を待つ。
実行中ゴールへのキャンセルは応答を待たないため、外部サーバーに応答送信失敗の警告が出る場合がある。
停止完了を確かめる場合は切断前にcancel()し、status=5を待つ。
サーバー側は新規受付を止めてRTCへcancel()を要求し、保留中の結果へstatus=6を返してから端点を解放する。
アプリケーションが所有する計算ワーカーはアプリケーションで停止・joinする。

**result()の後にその処理の通知を送ってはならない。** UUIDを持たない通知を次の処理へ誤配信しないため、
次のsend_goal()/rotate()を受けた際にも前のワーカーの終了を保証する必要がある。
RTCの操作や通知から自分のポートを停止・切断しない。操作は有限時間で戻る必要がある。
アプリケーションの通信ループはManager終了前に停止する。同じ接続はdeactivate後に再activateできる。

通信・状態・ライフサイクルはActionSession/ActionProvider/ActionConsumerおよび
ServerSession/ServerProvider/ServerConsumerで共通化し、ROS2型と値の変換をTraitsで定義する。
FibonacciTraits、RotateAbsoluteTraits、FibonacciServerTraitsを実装例とする。
任意の型をIDLから自動変換する機能ではない。
