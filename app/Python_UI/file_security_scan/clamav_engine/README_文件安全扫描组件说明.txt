文件安全扫描组件说明

一、这个目录是做什么的

本目录用于存放软件自带的 ClamAV 文件安全扫描组件。

软件在导入外部文件时，会先调用 scan_program/clamscan.exe 扫描文件。
只有扫描结果为安全时，文件才会被复制到软件项目目录中。

本组件不是完整的实时杀毒软件，只用于本软件“导入文件前”的安全检查。


二、目录结构说明

clamav_engine/
  scan_program/
    clamscan.exe
    libclamav.dll
    其他 ClamAV 运行所需的 dll
    certs/
      clamav.crt

  virus_database/
    main.cvd
    daily.cvd
    bytecode.cvd

  open_source_license/
    ClamAV_LICENSE.txt
    ClamAV_NOTICE.txt

  README_文件安全扫描组件说明.txt


三、各目录用途

scan_program/
用于存放 ClamAV 扫描程序和运行依赖文件。
其中 certs/ 用于存放 ClamAV 校验病毒库签名所需的证书文件。

virus_database/
用于存放 ClamAV 病毒库。
软件扫描文件时，会使用这里的病毒库判断文件是否存在风险。

open_source_license/
用于存放 ClamAV 的开源许可证和说明文件。
随软件刻盘分发时，不要删除这个目录。


四、不要删除或改名的文件

以下文件不要删除，也不要改名：

clamscan.exe
main.cvd
daily.cvd
bytecode.cvd
*.dll
certs/clamav.crt

原因：
clamscan.exe 是扫描程序。
*.dll 是扫描程序运行所需的依赖库。
main.cvd、daily.cvd、bytecode.cvd 是 ClamAV 标准病毒库文件。
certs/clamav.crt 用于校验病毒库签名。
修改名称可能导致扫描功能无法正常工作。


五、刻盘前需要检查什么

每次刻盘前，请确认以下文件存在：

scan_program/clamscan.exe
scan_program/certs/clamav.crt
virus_database/main.cvd
virus_database/daily.cvd
virus_database/bytecode.cvd
open_source_license/ClamAV_LICENSE.txt

如果缺少 clamscan.exe，软件会提示“未找到随盘文件安全扫描程序 clamscan.exe”。
如果缺少病毒库，软件会提示“ClamAV 病毒库文件缺失”。


六、病毒库更新说明

当前版本不在用户电脑上联网更新病毒库。

如果需要更新病毒库，请在打包或刻盘前，在维护电脑上更新 ClamAV 病毒库，
然后把新的病毒库文件放入：

clamav_engine/virus_database/

需要替换的文件通常包括：

main.cvd
daily.cvd
bytecode.cvd


七、扫描失败时软件会怎么做

如果文件安全扫描正常：

安全文件：允许导入
发现病毒：阻止导入

如果扫描程序缺失、病毒库缺失或扫描程序运行失败：

软件会阻止导入文件，并弹窗提示原因。


八、维护注意事项

1. 不要把本目录移动到其他位置。
2. 不要修改 clamscan.exe 的文件名。
3. 不要修改病毒库文件名。
4. 不要删除 open_source_license 目录。
5. 重新刻盘前，建议更新一次病毒库。
