import os
from gurux_dlms.GXDLMSClient import GXDLMSTranslatorStructure
from gurux_dlms.enums.Authentication import Authentication
from gurux_dlms.enums.InterfaceType import InterfaceType
from gurux_dlms.secure.GXDLMSSecureClient import GXDLMSSecureClient
from gurux_dlms.IGXCryptoNotifier import IGXCryptoNotifier
from gurux_common.GXCommon import GXCommon
from gurux_dlms.GXDLMSTranslator import GXDLMSTranslator
from gurux_dlms.asn.GXPkcs8 import GXPkcs8
from gurux_dlms.asn.GXx509Certificate import GXx509Certificate
from gurux_dlms.objects.enums.SecuritySuite import SecuritySuite
from gurux_dlms.objects.enums.CertificateType import CertificateType
from gurux_dlms.GXByteBuffer import GXByteBuffer
from gurux_dlms.compression.IGXCompressionNotifier import IGXCompressionNotifier
from gurux_dlms.compression.enums.CompressionOperation import CompressionOperation

class GXDLMSSecureClient2(
    GXDLMSSecureClient, IGXCryptoNotifier, IGXCompressionNotifier
):
    def __init__(
        self,
        useLogicalNameReferencing=False,
        clientAddress=16,
        serverAddress=1,
        forAuthentication=Authentication.NONE,
        password=None,
        interfaceType=InterfaceType.HDLC,
    ):
        GXDLMSSecureClient.__init__(
            self,
            useLogicalNameReferencing,
            clientAddress,
            serverAddress,
            forAuthentication,
            password,
            interfaceType,
        )
        self.__translator = GXDLMSTranslator()

    def onPduEventHandler(self, sender, complete, data):
        print("Decrypted PDU: " + GXCommon.toHex(data))
        if complete:
            try:
                print(self.__translator.pduToXml(data))
            except Exception as ex:
                print(str(ex))

    def getPath(self, securitySuite, certType, path, systemTitle):
        if securitySuite == SecuritySuite.SUITE_2:
            path = os.path.join(path, "384")

        if systemTitle is None:
            return path

        if certType == CertificateType.DIGITAL_SIGNATURE:
            prefix = "D"
        elif certType == CertificateType.KEY_AGREEMENT:
            prefix = "A"
        else:
            raise Exception("Invalid type.")
        filename = prefix + GXByteBuffer.hex(systemTitle, False) + ".pem"
        return os.path.join(path, filename)

    def onKey(self, sender, args):
        try:
            if args.encrypt:
                path = self.getPath(
                    args.securitySuite, args.certificateType, "Keys", args.systemTitle
                )
                args.privateKey = GXPkcs8.load(path).privateKey
            else:
                if not args.systemTitle:
                    path = self.getPath(
                        args.securitySuite,
                        args.certificateType,
                        "Certificates",
                        args.systemTitle,
                    )
                    pk = GXx509Certificate.search(path, args.systemTitle)
                    args.publicKey = pk.publicKey
                else:
                    path = self.getPath(
                        args.securitySuite,
                        args.certificateType,
                        "Certificates",
                        args.systemTitle,
                    )
                    pk = GXx509Certificate.load(path)
                    args.publicKey = pk.publicKey
        except Exception as ex:
            print(ex)

    def onCrypto(self, sender, args):
        pass

    def onCompression(self, args):
        pass
