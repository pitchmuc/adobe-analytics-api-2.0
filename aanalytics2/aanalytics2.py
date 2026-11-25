# Created by julien piccini
# email : piccini.julien@gmail.com
import json, os, re, io, time, warnings
import time, datetime
from concurrent import futures
from copy import deepcopy
from pathlib import Path
from typing import IO, Union, List
from collections import defaultdict
from itertools import tee
import logging

# Non standard libraries
import pandas as pd
from urllib import parse

from aanalytics2 import config as config_module, connector
from aanalytics2.projects import *
from aanalytics2.configs import ConfigObj
from aanalytics2.requestCreator import RequestCreator
from aanalytics2.workspace import Workspace, TargetWorkspace

JsonOrDataFrameType = Union[pd.DataFrame, dict]
JsonListOrDataFrameType = Union[pd.DataFrame, List[dict]]

class Login:
    """
    Class to connect to the the login company.
    """
    loggingEnabled = False
    logger = None

    def __init__(self, config: dict| ConfigObj |None = None, header: dict| None = None, retry: int = 0,
                 loggingObject: dict| None = None, proxy: str | dict | None = None) -> None:
        """
        Instantiate the Loggin class.
        Arguments:
            config : OPTIONAL : dictionary or ConfigObj with your configuration information. Falls back to global config.
            header : OPTIONAL : dictionary of your header. Falls back to global header.
            retry : OPTIONAL : if you want to retry, the number of time to retry
            loggingObject : OPTIONAL : If you want to set logging capability for your actions.
            proxy : OPTIONAL : Proxy to use for all requests (a URL string applied to both http and
                    https, or a dict such as {"http": "...", "https": "..."}). Falls back to the
                    "proxy" key of config when not passed explicitly. Not required — omit it to
                    connect without a proxy.
        """
        if config is None:
            config_data = config_module.config_object
        elif config is not None and type(config) == ConfigObj:
            config_data = config.config
        elif config is not None and type(config) == dict:
            config_data = config
        if header is None:
            if type(config) == ConfigObj:
                header = config.header
            else:
                header = config_module.header
        if loggingObject is not None and sorted(["level", "stream", "format", "filename", "file"]) == sorted(
                list(loggingObject.keys())):
            self.loggingEnabled = True
            self.logger = logging.getLogger(f"{__name__}.login")
            self.logger.setLevel(loggingObject["level"])
            if type(loggingObject["format"]) == str:
                formatter = logging.Formatter(loggingObject["format"])
            elif type(loggingObject["format"]) == logging.Formatter:
                formatter = loggingObject["format"]
            if loggingObject["file"]:
                fileHandler = logging.FileHandler(loggingObject["filename"])
                fileHandler.setFormatter(formatter)
                self.logger.addHandler(fileHandler)
            if loggingObject["stream"]:
                streamHandler = logging.StreamHandler()
                streamHandler.setFormatter(formatter)
                self.logger.addHandler(streamHandler)
        self.connector = connector.AdobeRequest(
            config_object=config_data, header=header, retry=retry, loggingEnabled=self.loggingEnabled,
            logger=self.logger, proxy=proxy)
        self.header = self.connector.header
        self.COMPANY_IDS = {}
        self.retry = retry
        self.proxy = self.connector.proxies

    def getCompanyId(self, verbose: bool = False) -> dict:
        """
        Retrieve the company ids for later call for the properties.
        """
        if self.loggingEnabled:
            self.logger.debug("getCompanyId start")
        res = self.connector.getData(
            "https://analytics.adobe.io/discovery/me", headers=self.header)
        json_res = res
        if self.loggingEnabled:
            self.logger.debug(f"getCompanyId reponse: {json_res}")
        try:
            companies = json_res['imsOrgs'][0]['companies']
            self.COMPANY_IDS = json_res['imsOrgs'][0]['companies']
            return companies
        except:
            if verbose:
                print("exception when trying to get companies with parameter 'all'")
                print(json_res)
            if self.loggingEnabled:
                self.logger.error(f"Error trying to get companyId: {json_res}")
            return None

    def createAnalyticsConnection(self, companyId: str = None, loggingObject: dict = None, verbose: bool = False) -> object:
        """
        Returns an instance of the Analytics class so you can query the different elements from that instance.
        Arguments:
            companyId: REQUIRED : The globalCompanyId that you want to use in your connection
            loggingObject : OPTIONAL : If you want to set logging capability for your actions.
            verbose : OPTIONAL : Print diagnostic messages to stdout when True (default False).
        the retry parameter set in the previous class instantiation will be used here.
        """
        analytics = Analytics(company_id=companyId,
                              config_object=self.connector.config, header=self.header, retry=self.retry,
                              loggingObject=loggingObject, verbose=verbose)
        return analytics


class Analytics:
    """
    Class that instantiate a connection to a single login company.
    """
    # Endpoints
    header = {"Accept": "application/json",
              "Content-Type": "application/json",
              "Authorization": "Bearer ",
              "X-Api-Key": ""
              }
    _endpoint = 'https://analytics.adobe.io/api'
    _getRS = '/collections/suites'
    _getDimensions = '/dimensions'
    _getMetrics = '/metrics'
    _getSegments = '/segments'
    _getCalcMetrics = '/calculatedmetrics'
    _getDateRanges = '/dateranges'
    _getReport = '/reports'
    _classification = '/classifications'
    _getAlerts = '/1.0/alerts'
    loggingEnabled = False
    logger = None

    JSON_CLASSIFICATION_IMPORT_JOB = {
          "dataFormat": "json",
          "encoding": "UTF8",
          "jobName": "",
          "notifications": [
            {
              "method": "email",
              "state": "completed",
              "recipients": [
                "example@example.com"
              ]
            }
          ],
          "listDelimiter": ",",
          "source": "Direct API Upload",
          "data":[{'key':'','data':{}}]
        }
    JSON_CLASSIFICATION_DATA = {
    "key": "",
    "data": {
        "classification":"",
        "" : "",
    }}

    def __init__(self,
                 company_id: str = None,
                 config_object: dict = None,
                 config: dict = None,
                 header: dict = None,
                 retry: int = 0,
                 loggingObject: dict = None,
                 proxy: str | dict | None = None,
                 verbose: bool = False):
        """
        Instantiate the Analytics class.
        The Analytics class will be automatically connected to the API 2.0.
        You have possibility to review the connection detail by looking into the connector instance.
        "header", "company_id" and "endpoint_company" are attribute accessible for debugging.
        Arguments:
            company_id : REQUIRED : company ID retrieved by the getCompanyId
            retry : OPTIONAL : Number of time you want to retrieve fail calls
            loggingObject : OPTIONAL : logging object to log actions during runtime.
            config_object : OPTIONAL : config dict to be used for setting token. Falls back to the global config.
            config : OPTIONAL : alias for config_object; used when unpacking a ConfigObj via **cfg.
            header : OPTIONAL : header dict for all requests. Falls back to the global header.
            proxy : OPTIONAL : Proxy to use for all requests (a URL string applied to both http and
                    https, or a dict such as {"http": "...", "https": "..."}). Falls back to the
                    "proxy" key of config_object when not passed explicitly. Not required — omit it
                    to connect without a proxy.
        """
        if company_id is None:
            raise AttributeError(
                'Expected "company_id" to be referenced.\nPlease ensure you pass the globalCompanyId when instantiating this class.')
        # Resolve config: explicit config_object > config alias (from ConfigObj unpacking) > global default
        if config is not None:
            config_object = config.to_dict()
        elif config_object is None:
            config_object = config if config is not None else config_module.config_object
        if header is None:
            if config is not None:
                header = config.header
            else:
                header = config_module.header
        if loggingObject is not None and sorted(["level", "stream", "format", "filename", "file"]) == sorted(
                list(loggingObject.keys())):
            self.loggingEnabled = True
            self.logger = logging.getLogger(f"{__name__}.analytics")
            self.logger.setLevel(loggingObject["level"])
            if type(loggingObject["format"]) == str:
                formatter = logging.Formatter(loggingObject["format"])
            elif type(loggingObject["format"]) == logging.Formatter:
                formatter = loggingObject["format"]
            if loggingObject["file"]:
                fileHandler = logging.FileHandler(loggingObject["filename"])
                fileHandler.setFormatter(formatter)
                self.logger.addHandler(fileHandler)
            if loggingObject["stream"]:
                streamHandler = logging.StreamHandler()
                streamHandler.setFormatter(formatter)
                self.logger.addHandler(streamHandler)
        self.connector = connector.AdobeRequest(
            config_object=config_object, header=header, verbose=verbose, retry=retry, loggingEnabled=self.loggingEnabled,
            logger=self.logger,company_id=company_id, proxy=proxy)
        self.verbose = verbose
        self.header = self.connector.header
        self.endpoint_company = f"{self._endpoint}/{company_id}"
        self.schedulerEndpoint = None  # resolved lazily via _getSchedulerEndpoint()
        self.company_id = company_id
        self.proxy = self.connector.proxies
        self.listProjectIds = []
        self.projectsDetails = {}
        self.segments = []
        self.calculatedMetrics = []
        try:
            import importlib.resources as pkg_resources
            pathLOGS = pkg_resources.path(
                "aanalytics2", "eventType_usageLogs.pickle")
        except ImportError:
            try:
                # Try backported to PY<37 `importlib_resources`.
                import pkg_resources
                pathLOGS = pkg_resources.resource_filename(
                    "aanalytics2", "eventType_usageLogs.pickle")
            except:
                if verbose:
                    print('Empty LOGS_EVENT_TYPE attribute')
        try:
            with pathLOGS as f:
                self.LOGS_EVENT_TYPE = pd.read_pickle(f)
        except:
            self.LOGS_EVENT_TYPE = "no data"

    def __str__(self) -> str:
        obj = {
            "endpoint": self.endpoint_company,
            "companyId": self.company_id,
            "header": self.header,
            "token": self.connector.config['token']
        }
        return json.dumps(obj, indent=4)

    def __repr__(self) -> str:
        obj = {
            "endpoint": self.endpoint_company,
            "companyId": self.company_id,
            "header": self.header,
            "token": self.connector.config['token']
        }
        return json.dumps(obj, indent=4)

    def refreshToken(self, token: str = None):
        if token is None:
            raise AttributeError(
                'Expected "token" to be referenced.\nPlease ensure you pass the token.')
        self.header['Authorization'] = "Bearer " + token

    def decodeAArequests(self, file: IO = None, urls: Union[list, str] = None, save: bool = False,
                         **kwargs) -> pd.DataFrame:
        """
        Takes any of the parameter to load adobe url and decompose the requests into a dataframe, that you can save if you want.
        Arguments:
            file : OPTIONAL : file referencing the different requests saved (excel, or txt)
            urls : OPTIONAL : list of requests (or a single request) that you want to decode.
            save : OPTIONAL : parameter to save your decode list into a csv file.
        Returns a dataframe.
        possible kwargs:
            encoding : the type of encoding to decode the file
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting decodeAArequests")
        if file is None and urls is None:
            raise ValueError("Require at least file or urls to contains data")
        if file is not None:
            if '.txt' in file:
                with open(file, 'r', encoding=kwargs.get('encoding', 'utf-8')) as f:
                    urls = f.readlines()  ## passing decoding to urls
            elif '.xlsx' in file:
                temp_df = pd.read_excel(file, header=None)
                urls = list(temp_df[0])  ## passing decoding to urls
        if urls is not None:
            if type(urls) == str:
                data = parse.parse_qsl(urls)
                df = pd.DataFrame(data)
                df.columns = ['index', 'request']
                df.set_index('index', inplace=True)
                if save:
                    df.to_csv(f'request_{int(time.time())}.csv')
                return df
            elif type(urls) == list:  ## decoding list of strings
                tmp_list = [parse.parse_qsl(data) for data in urls]
                tmp_dfs = [pd.DataFrame(data) for data in tmp_list]
                tmp_dfs2 = []
                for df, index in zip(tmp_dfs, range(len(tmp_dfs))):
                    df.columns = ['index', f"request {index + 1}"]
                    ## cleanup timestamp from request url
                    string = df.iloc[0, 0]
                    if 'http' in string:
                        df.iloc[0, 0] = re.search('http.*://(.+?)/s[0-9]+.*', string).group(1)  # tracking server
                    else:
                        df.iloc[0, 0] = string
                    df.set_index('index', inplace=True)
                    new_df = df
                    tmp_dfs2.append(new_df)
                df_full = pd.concat(tmp_dfs2, axis=1)
        if save:
            df_full.to_csv(f'requests_{int(time.time())}.csv')
        return df_full

    def _checkListingPage(self, res, method: str, page: int = 0) -> None:
        """
        Raise a ValueError when a page of a paged listing is an error body instead of a page of results.
        Arguments:
            res : REQUIRED : the response of the request.
            method : REQUIRED : the name of the method, used in the error message.
            page : OPTIONAL : the page number, used in the error message.
        """
        if isinstance(res, dict) and isinstance(res.get('content'), list):
            return
        if isinstance(res, dict):
            code = res.get("errorCode") or res.get("error_code") or res.get("statusCode")
            description = res.get("errorDescription") or res.get("message") or res.get("error")
            reason = f"{code}: {description}"
        else:
            reason = str(res)[:200]
        raise ValueError(f"{method} did not return page {page} of the results. The API returned: {reason}")

    def getReportSuites(self, txt: str = None, rsid_list: str = None, limit: int = 100, extended_info: bool = False,
                        save: bool = False, verbose: bool = False) -> list:
        """
        Get the reportSuite IDs data. Returns a dataframe of reportSuite name and report suite id.
        Arguments:
            txt : OPTIONAL : returns the reportSuites that matches a speific text field
            rsid_list : OPTIONAL : returns the reportSuites that matches the list of rsids set
            limit : OPTIONAL : How many reportSuite retrieves per serverCall
            save : OPTIONAL : if set to True, it will save the list in a file. (Default False)

        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getReportSuite")
        nb_error, nb_empty = 0, 0  # use for multi-thread loop
        params = {}
        params.update({'limit': str(limit)})
        params.update({'page': '0'})
        if txt is not None:
            params.update({'rsidContains': str(txt)})
        if rsid_list is not None:
            params.update({'rsids': str(rsid_list)})
        params.update(
            {"expansion": "name,parentRsid,currency,calendarType,timezoneZoneinfo"})
        if self.loggingEnabled:
            self.logger.debug(f"parameters : {params}")
        rsids = self.connector.getData(self.endpoint_company + self._getRS,
                                       params=params, headers=self.header)
        self._checkListingPage(rsids, "getReportSuites")
        content = rsids['content']
        if not extended_info:
            list_content = [{'name': item['name'], 'rsid': item['rsid']}
                            for item in content]
            df_rsids = pd.DataFrame(list_content)
        else:
            df_rsids = pd.DataFrame(content)
        total_page = rsids['totalPages']
        last_page = rsids['lastPage']
        if not last_page:  # if last_page =False
            callsToMake = total_page
            list_params = [{**params, 'page': page}
                           for page in range(1, callsToMake)]
            list_urls = [self.endpoint_company +
                         self._getRS for x in range(1, callsToMake)]
            listheaders = [self.header for x in range(1, callsToMake)]
            workers = min(10, total_page)
            with futures.ThreadPoolExecutor(workers) as executor:
                res = executor.map(lambda x, y, z: self.connector.getData(
                    x, y, headers=z), list_urls, list_params, listheaders)
            res = list(res)
            for page, elem in zip(range(1, callsToMake), res):
                self._checkListingPage(elem, "getReportSuites", page)
            list_data = [val for r in res for val in r['content']]
            nb_empty = sum(1 for elem in res if 'content' in elem.keys() and len(
                elem['content']) == 0)
            if not extended_info:
                list_append = [{'name': item['name'], 'rsid': item['rsid']}
                               for item in list_data]
                df_append = pd.DataFrame(list_append)
            else:
                df_append = pd.DataFrame(list_data)
            df_rsids = pd.concat([df_rsids, df_append], ignore_index=True)
        if save:
            if self.loggingEnabled:
                self.logger.debug(f"saving rsids : {params}")
            df_rsids.to_csv('RSIDS.csv', sep='\t')
        if nb_error > 0 or nb_empty > 0:
            message = f'WARNING : Retrieved data are partial.\n{nb_error}/{len(list_urls) + 1} requests returned an error.\n{nb_empty}/{len(list_urls)} requests returned an empty response. \nTry to use filter to retrieve reportSuite or increase limit per request'
            if verbose:
                print(message)
            if self.loggingEnabled:
                self.logger.warning(message)
        return df_rsids

    def getVirtualReportSuites(self, extended_info: bool = False, limit: int = 100, filterIds: str = None,
                               idContains: str = None, segmentIds: str = None, save: bool = False,
                               verbose: bool = False) -> list:
        """
        return a lit of virtual reportSuites and their id. It can contain more information if expansion is selected.
        Arguments:
            extended_info : OPTIONAL : boolean to retrieve the maximum of information.
            limit : OPTIONAL : How many reportSuite retrieves per serverCall
            filterIds : OPTIONAL : comma delimited list of virtual reportSuite ID  to be retrieved.
            idContains : OPTIONAL : element that should be contained in the Virtual ReportSuite Id
            segmentIds : OPTIONAL : comma delimited list of segmentId contained in the VRSID
            save : OPTIONAL : if set to True, it will save the list in a file. (Default False)
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getVirtualReportSuites")
        expansion_values = "globalCompanyKey,parentRsid,parentRsidName,timezone,timezoneZoneinfo,currentTimezoneOffset,segmentList,description,modified,isDeleted,dataCurrentAsOf,compatibility,dataSchema,sessionDefinition,curatedComponents,type"
        params = {"limit": limit}
        nb_error = 0
        nb_empty = 0
        list_urls = []
        if extended_info:
            params['expansion'] = expansion_values
        if filterIds is not None:
            params['filterByIds'] = filterIds
        if idContains is not None:
            params['idContains'] = idContains
        if segmentIds is not None:
            params['segmentIds'] = segmentIds
        path = f"{self.endpoint_company}/reportsuites/virtualreportsuites"
        if self.loggingEnabled:
            self.logger.debug(f"params: {params}")
        vrsid = self.connector.getData(
            path, params=params, headers=self.header)
        self._checkListingPage(vrsid, "getVirtualReportSuites")
        content = vrsid['content']
        if not extended_info:
            list_content = [{'name': item['name'], 'vrsid': item['id']}
                            for item in content]
            df_vrsids = pd.DataFrame(list_content)
        else:
            df_vrsids = pd.DataFrame(content)
        total_page = vrsid['totalPages']
        last_page = vrsid['lastPage']
        if not last_page:  # if last_page =False
            callsToMake = total_page
            list_params = [{**params, 'page': page}
                           for page in range(1, callsToMake)]
            list_urls = [path for x in range(1, callsToMake)]
            listheaders = [self.header for x in range(1, callsToMake)]
            workers = min(10, total_page)
            with futures.ThreadPoolExecutor(workers) as executor:
                res = executor.map(lambda x, y, z: self.connector.getData(
                    x, y, headers=z), list_urls, list_params, listheaders)
            res = list(res)
            for page, elem in zip(range(1, callsToMake), res):
                self._checkListingPage(elem, "getVirtualReportSuites", page)
            list_data = [val for r in res for val in r['content']]
            nb_empty = sum(1 for elem in res if 'content' in elem.keys() and len(
                elem['content']) == 0)
            if not extended_info:
                list_append = [{'name': item['name'], 'vrsid': item['id']}
                               for item in list_data]
                df_append = pd.DataFrame(list_append)
            else:
                df_append = pd.DataFrame(list_data)
            df_vrsids = pd.concat([df_vrsids, df_append], ignore_index=True)
        if save:
            df_vrsids.to_csv('VRSIDS.csv', sep='\t')
        if nb_error > 0 or nb_empty > 0:
            message = f'WARNING : Retrieved data are partial.\n{nb_error}/{len(list_urls) + 1} requests returned an error.\n{nb_empty}/{len(list_urls)} requests returned an empty response. \nTry to use filter to retrieve reportSuite or increase limit per request'
            if verbose:
                print(message)
            if self.loggingEnabled:
                self.logger.warning(message)
        return df_vrsids

    def getVirtualReportSuite(self, vrsid: str = None, extended_info: bool = False,
                              format: str = 'df') -> JsonOrDataFrameType:
        """
        return a single virtual report suite ID information as dataframe.
        Arguments:
            vrsid : REQUIRED : The virtual reportSuite to be retrieved
            extended_info : OPTIONAL : boolean to add more information
            format : OPTIONAL : format of the output. 2 values "df" for dataframe and "raw" for raw json.
        """
        if vrsid is None:
            raise Exception("require a Virtual ReportSuite ID")
        if self.loggingEnabled:
            self.logger.debug(f"Starting getVirtualReportSuite for {vrsid}")
        expansion_values = "globalCompanyKey,parentRsid,parentRsidName,timezone,timezoneZoneinfo,currentTimezoneOffset,segmentList,description,modified,isDeleted,dataCurrentAsOf,compatibility,dataSchema,sessionDefinition,curatedComponents,type"
        params = {}
        if extended_info:
            params['expansion'] = expansion_values
        path = f"/reportsuites/virtualreportsuites/{vrsid}"
        data = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        if format == "df":
            data = pd.DataFrame({vrsid: data})
        return data

    def getVirtualReportSuiteComponents(self, vrsid: str = None, nan_value=""):
        """
        Uses the getVirtualReportSuite function to get a VRS and returns
        the VRS components for a VRS as a dataframe. 
        VRS must have Component Curation enabled.
        Arguments:
            vrsid : REQUIRED : Virtual Report Suite ID
            nan_value : OPTIONAL : how to handle empty cells, default = ""
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getVirtualReportSuiteComponents")
        vrs_data = self.getVirtualReportSuite(extended_info=True, vrsid=vrsid)
        if "curatedComponents" not in vrs_data.index:
            return pd.DataFrame()
        components_cell = vrs_data[vrs_data.index ==
                                   "curatedComponents"].iloc[0, 0]
        return pd.DataFrame(components_cell).fillna(value=nan_value)
    
    def getReportSuiteTimeZones(self)->dict:
        """
        Return the list of timezones ID that can be used for reportSuite creation.
        """
        path = "/reportsuites/reportsuites/timezones"
        if self.loggingEnabled:
            self.logger.debug(f"Starting getReportSuiteTimeZones")
        res = self.connector.getData(
            self.endpoint_company + path, headers=self.header)
        return res

    def createVirtualReportSuite(self, name: str = None, parentRsid: str = None, segmentList: list = None,
                                 dataSchema: str = "Cache", data_dict: dict = None, **kwargs) -> dict:
        """
        Create a new virtual report suite based on the information provided.
        Arguments:
            name : REQUIRED : name of the virtual reportSuite
            parentRsid : REQUIRED : Parent reportSuite ID for the VRS
            segmentLists : REQUIRED : list of segment id to be applied on the ReportSuite.
            dataSchema : REQUIRED : Type of schema used for the VRSID. (default "Cache")
            data_dict : OPTIONAL : you can pass directly the dictionary.
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting createVirtualReportSuite")
        path = f"{self.endpoint_company}/reportsuites/virtualreportsuites"
        expansion_values = "globalCompanyKey,parentRsid,parentRsidName,timezone,timezoneZoneinfo,currentTimezoneOffset,segmentList,description,modified,isDeleted,dataCurrentAsOf,compatibility,dataSchema,sessionDefinition,curatedComponents,type"
        params = {'expansion': expansion_values}
        if data_dict is None:
            body = {
                "name": name,
                "parentRsid": parentRsid,
                "segmentList": segmentList,
                "dataSchema": dataSchema,
                "description": kwargs.get('description', '')
            }
        else:
            if 'name' not in data_dict.keys() or 'parentRsid' not in data_dict.keys() or 'segmentList' not in data_dict.keys() or 'dataSchema' not in data_dict.keys():
                if self.loggingEnabled:
                    self.logger.error(
                        f"Missing one or more fundamental keys : name, parentRsid, segmentList, dataSchema")
                raise Exception("Missing one or more fundamental keys : name, parentRsid, segmentList, dataSchema")
            body = data_dict
        res = self.connector.postData(
            path, params=params, data=body, headers=self.header)
        return res

    def getReportSuite(self, rsid:str=None)->dict:
        """
        Get a unique reportSuite information based on the rsid passed.
        Argument: 
            rsid : REQUIRED : The reportSuite ID to retrieve.
        """
        if rsid is None:
            raise Exception("require a reportSuite ID")
        params = {'expansion': "name,parentRsid,calendarType,timezoneZoneinfo",}
        path = f"/report_suites/collections/suites/{rsid}"
        res = self.connector.getData(self.endpoint_company + path,params=params)
        return res
    
    def createReportSuite(self,rsid:str=None,name:str=None,hits:int=1000000,timezone:str='Europe/Berlin',currency:str="EUR",baseUrl:str=None)->dict:
        """
        Create a reportSuite.
        Arguments:
            rsid : REQUIRED : The reportSuite ID to create.
            name : REQUIRED : The name of the reportSuite to create.
            hits : OPTIONAL : The number of hits per day. Default 1,000,000
            timezone : OPTIONAL : The timezone of the reportSuite. Default Europe/Berlin
            currency : OPTIONAL : The currency of the reportSuite. Default EUR
            baseUrl : OPTIONAL : The baseUrl of the reportSuite. Default None.
        Returns the response of the creation.
        """
        path = f"/report_suites/reportsuites/{rsid}"
        if name is None:
            raise Exception("require a name for the reportSuite")
        body = {
            "name": name,
            "hitsPerDay": hits,
            "timezone": timezone,
            "baseUrl" : baseUrl,
            "currency" : currency,
            }
        res = self.connector.postData(self.endpoint_company + path, data=body, headers=self.header)
        return res
        

    def updateVirtualReportSuite(self, vrsid: str = None, data_dict: dict = None, **kwargs) -> dict:
        """
        Updates a Virtual Report Suite based on a JSON-like dictionary (same structure as createVirtualReportSuite)
        Note that to update components, you need to supply ALL components currently associated with this suite.
        Supplying only the components you want to change will remove all others from the VR Suite!
        Arguments:
            vrsid : REQUIRED : The id of the virtual report suite to update
            data_dict : a json-like dictionary of the vrs data to update
        """
        if vrsid is None:
            raise Exception("require a virtual reportSuite ID")
        if self.loggingEnabled:
            self.logger.debug(f"Starting updateVirtualReportSuite for {vrsid}")
        path = f"{self.endpoint_company}/reportsuites/virtualreportsuites/{vrsid}"
        body = data_dict
        res = self.connector.putData(path, data=body, headers=self.header)
        if self.loggingEnabled:
            self.logger.debug(f"updateVirtualReportSuite response : {res}")
        return res

    def deleteVirtualReportSuite(self, vrsid: str = None) -> str:
        """
        Delete a Virtual Report Suite based on the id passed.
        Arguments:
            vrsid : REQUIRED : The id of the virtual reportSuite to delete.
        """
        if vrsid is None:
            raise Exception("require a Virtual ReportSuite ID")
        if self.loggingEnabled:
            self.logger.debug(f"Starting deleteVirtualReportSuite for {vrsid}")
        path = f"{self.endpoint_company}/reportsuites/virtualreportsuites/{vrsid}"
        res = self.connector.deleteData(path, headers=self.header)
        if self.loggingEnabled:
            self.logger.debug(f"deleteVirtualReportSuite {vrsid} response : {res}")
        return res

    def validateVirtualReportSuite(self, name: str = None, parentRsid: str = None, segmentList: list = None,
                                   dataSchema: str = "Cache", data_dict: dict = None, **kwargs) -> dict:
        """
        Validate the object to create a new virtual report suite based on the information provided.
        Arguments:
            name : REQUIRED : name of the virtual reportSuite
            parentRsid : REQUIRED : Parent reportSuite ID for the VRS
            segmentLists : REQUIRED : list of segment ids to be applied on the ReportSuite.
            dataSchema : REQUIRED : Type of schema used for the VRSID (default : Cache).
            data_dict : OPTIONAL : you can pass directly the dictionary.
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting validateVirtualReportSuite")
        path = f"{self.endpoint_company}/reportsuites/virtualreportsuites/validate"
        expansion_values = "globalCompanyKey, parentRsid, parentRsidName, timezone, timezoneZoneinfo, currentTimezoneOffset, segmentList, description, modified, isDeleted, dataCurrentAsOf, compatibility, dataSchema, sessionDefinition, curatedComponents, type"
        if data_dict is None:
            body = {
                "name": name,
                "parentRsid": parentRsid,
                "segmentList": segmentList,
                "dataSchema": dataSchema,
                "description": kwargs.get('description', '')
            }
        else:
            if 'name' not in data_dict.keys() or 'parentRsid' not in data_dict.keys() or 'segmentList' not in data_dict.keys() or 'dataSchema' not in data_dict.keys():
                raise Exception(
                    "Missing one or more fundamental keys : name, parentRsid, segmentList, dataSchema")
            body = data_dict
        res = self.connector.postData(path, data=body, headers=self.header)
        if self.loggingEnabled:
            self.logger.debug(f"validateVirtualReportSuite response : {res}")
        return res

    def getDimensions(self, rsid: str, tags: bool = False, description: bool = False, save=False,format='df',
                      **kwargs) -> JsonListOrDataFrameType:
        """
        Retrieve the list of dimensions from a specific reportSuite. Shrink columns to simplify output.
        Returns the data frame of available dimensions.
        Arguments:
            rsid : REQUIRED : Report Suite ID from which you want the dimensions
            tags : OPTIONAL : If you would like to have additional information, such as tags. (bool : default False)
            description : OPTIONAL : Trying to add the description column. It may break the method.
            save : OPTIONAL : If set to True, it will save the info in a csv file (bool : default False)
            format : OPTIONAL : Specify the type of format to return, default "df" for dataframe, other options "raw" for a list.
        Possible kwargs:
            full : Boolean : Doesn't shrink the number of columns if set to true
            example : getDimensions(rsid,full=True)
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getDimensions")
        params = {}
        if tags:
            params.update({'expansion': 'tags'})
        params.update({'rsid': rsid})
        dims = self.connector.getData(self.endpoint_company + self._getDimensions, params=params, headers=self.header)
        if format == 'raw':
            return dims
        df_dims = pd.DataFrame(dims)
        columns = ['id', 'name', 'category', 'type',
                   'parent', 'pathable']
        for col in columns:
            if col not in df_dims.columns:
                df_dims[col] = ""
        if description:
            columns.append('description')
        if kwargs.get('full', False):
            new_cols = pd.DataFrame(df_dims.support.values.tolist(),
                                    columns=['support_oberon', 'support_dw',
                                             'support_realtime'])  # extract list in column
            new_df = df_dims.merge(new_cols, right_index=True, left_index=True)
            new_df.drop(['reportable', 'support'], axis=1, inplace=True)
            df_dims = new_df
        else:
            df_dims = df_dims[columns]
        if save:
            df_dims.to_csv(f'dimensions_{rsid}.csv')
        return df_dims

    def getMetrics(self, rsid: str, tags: bool = False, save=False, description: bool = False, dataGroup: bool = False, format:str='df',
                   **kwargs) -> JsonListOrDataFrameType:
        """
        Retrieve the list of metrics from a specific reportSuite. Shrink columns to simplify output.
        Returns the data frame of available metrics.
        Arguments:
            rsid : REQUIRED : Report Suite ID from which you want the dimensions (str)
            tags : OPTIONAL : If you would like to have additional information, such as tags.(bool : default False)
            dataGroup : OPTIONAL : Adding dataGroups to the column exported. Default False.
                May break the report.
            save : OPTIONAL : If set to True, it will save the info in a csv file (bool : default False)
            format : OPTIONAL : Specify the type of format to return, default "df" for dataframe, other options "raw" for a list.
        Possible kwargs:
            full : Boolean : Doesn't shrink the number of columns if set to true.
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getMetrics")
        params = {}
        if tags:
            params.update({'expansion': 'tags'})
        params.update({'rsid': rsid})
        metrics = self.connector.getData(self.endpoint_company +
                                         self._getMetrics, 
                                         params=params, 
                                         headers=self.header)
        if format == "df":
            metrics = pd.DataFrame(metrics)
            columns = ['id', 'name', 'category', 'type',
                    'precision', 'segmentable']
            if dataGroup:
                columns.append('dataGroup')
            if description:
                columns.append('description')
            if kwargs.get('full', False):
                new_cols = pd.DataFrame(metrics.support.values.tolist(),
                                        columns=['support_oberon', 'support_dw', 'support_realtime'])
                new_df = metrics.merge(
                    new_cols, right_index=True, left_index=True)
                new_df.drop('support', axis=1, inplace=True)
                metrics = new_df
            else:
                metrics = metrics[columns]
        if save:
            if format == 'df':
                metrics.to_csv(f'metrics_{rsid}.csv', sep='\t')
            elif format == 'raw':
                with open(f'metrics_{rsid}.json','w') as f:
                    json.dump(metrics,f)
        return metrics

    def getUsers(self, format:str='df',save: bool = False, **kwargs) -> JsonListOrDataFrameType:
        """
        Retrieve the list of users for a login company.Returns a data frame.
        Arguments:
            save : OPTIONAL : Save the data in a file (bool : default False).
            format = OPTIONAL : format of the output. 2 values "df" for dataframe and "raw" for raw json.
        Possible kwargs:
            limit :  Nummber of results per requests. Default 100.
            expansion : string list such as "lastAccess,createDate"
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getUsers")
        list_urls = []
        nb_error, nb_empty = 0, 0  # use for multi-thread loop
        params = {'limit': kwargs.get('limit', 100)}
        if kwargs.get("expansion", None) is not None:
            params["expansion"] = kwargs.get("expansion", None)
        path = "/users"
        users = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        data = users.get('content',[])
        lastPage = users.get('lastPage',True)
        if not lastPage:  # check if lastpage is inversed of False
            callsToMake = users['totalPages']
            list_params = [{'limit': params['limit'], 'page': page}
                           for page in range(1, callsToMake)]
            list_urls = [self.endpoint_company +
                         "/users" for x in range(1, callsToMake)]
            listheaders = [self.header
                           for x in range(1, callsToMake)]
            workers = min(10, len(list_params))
            with futures.ThreadPoolExecutor(workers) as executor:
                res = executor.map(lambda x, y, z: self.connector.getData(x, y, headers=z), list_urls,
                                   list_params, listheaders)
            res = list(res)
            users_lists = [elem['content']
                           for elem in res if 'content' in elem.keys()]
            nb_error = sum(1 for elem in res if 'error_code' in elem.keys())
            nb_empty = sum(1 for elem in res if 'content' in elem.keys()
                           and len(elem['content']) == 0)
            append_data = [val for sublist in [data for data in users_lists]
                           for val in sublist]  # flatten list of list
            data += append_data
        if format == 'raw':
            if save:
                with open(f'users_{int(time.time())}.json', 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=4)
            return data
        df_users = pd.DataFrame(data)
        if df_users.empty == False:
            columns = ['email', 'login', 'fullName', 'firstName', 'lastName', 'admin', 'loginId', 'imsUserId',
                    'createDate', 'lastAccess', 'title', 'disabled', 'phoneNumber', 'companyid']
            columns = [col for col in columns if col in df_users.columns]
            df_users = df_users[columns]
            df_users['createDate'] = pd.to_datetime(df_users['createDate'])
            df_users['lastAccess'] = pd.to_datetime(df_users['lastAccess'])
        if save:
            df_users.to_csv(f'users_{int(time.time())}.csv', sep='\t')
        if (nb_error > 0 or nb_empty > 0) and verbose:
            print(
                f'WARNING : Retrieved data are partial.\n{nb_error}/{len(list_urls) + 1} requests returned an error.\n{nb_empty}/{len(list_urls)} requests returned an empty response. \nTry to use filter to retrieve users or increase limit')
        return df_users

    def getUserMe(self, loginId: str = None) -> dict:
        """
        Retrieve a single user based on its loginId
        Argument:
            loginId : REQUIRED : Login ID for the user
        """
        path = f"/users/me"
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def getSegments(self, name: str = None, tagNames: str = None, inclType: str = 'all', rsids_list: list = None,
                    sidFilter: list = None, extended_info: bool = False, format: str = "df", save: bool = False,
                    verbose: bool = False, **kwargs) -> JsonListOrDataFrameType:
        """
        Retrieve the list of segments. Returns a data frame.
        Arguments:
            name : OPTIONAL : Filter to only include segments that contains the name (str)
            tagNames : OPTIONAL : Filter list to only include segments that contains one of the tags (string delimited with comma, can be list as well)
            inclType : OPTIONAL : type of segments to be retrieved.(str) Possible values:
                - all : Default value (all segments possibles)
                - shared : shared segments
                - template : template segments
                - deleted : deleted segments
                - internal : internal segments
                - curatedItem : curated segments
            rsid_list : OPTIONAL : Filter list to only include segments tied to specified RSID list (list)
            sidFilter : OPTIONAL : Filter list to only include segments in the specified list (list)
            extended_info : OPTIONAL : additional segment metadata fields to include on response (bool : default False)
                if set to true, returns reportSuiteName, ownerFullName, created, modified, tags, compatibility, definition, shares, publishingStatus, lastRecordedAccess
            format : OPTIONAL : defined the format returned by the query. (Default df)
                possibe values :
                    "df" : default value that return a dataframe
                    "raw": return a list of value.
            save : OPTIONAL : If set to True, it will save the info in a csv file (bool : default False)
            verbose : OPTIONAL : If set to True, print some information

        Possible kwargs:
            limit : number of segments retrieved by request. default 500: Limited to 1000 by the AnalyticsAPI.

        NOTE : Segment Endpoint doesn't support multi-threading. Default to 500.
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getSegments")
        limit = int(kwargs.get('limit', 500))
        params = {'includeType': 'all', 'limit': limit}
        if extended_info:
            params.update(
                {'expansion': 'reportSuiteName,ownerFullName,created,modified,tags,compatibility,definition,shares,publishingStatus,lastRecordedAccess'})
        if name is not None:
            params.update({'name': str(name)})
        if tagNames is not None:
            if type(tagNames) == list:
                tagNames = ','.join(tagNames)
            params.update({'tagNames': tagNames})
        if inclType != 'all':
            params['includeType'] = inclType
        if rsids_list is not None:
            if type(rsids_list) == list:
                rsids_list = ','.join(rsids_list)
            params.update({'rsids': rsids_list})
        if sidFilter is not None:
            if type(sidFilter) == list:
                sidFilter = ','.join(sidFilter)
            params.update({'segmentFilter': sidFilter})
        data = []
        lastPage = False
        page_nb = 0
        if verbose:
            print("Starting requesting segments")
        while not lastPage:
            params['page'] = page_nb
            segs = self.connector.getData(self.endpoint_company +
                                          self._getSegments, params=params, headers=self.header)
            self._checkListingPage(segs, "getSegments", page_nb)
            data += segs['content']
            lastPage = segs['lastPage']
            page_nb += 1
            if verbose and page_nb % 10 == 0:
                print(f"request #{page_nb / 10}")
        if format == "df":
            segments = pd.DataFrame(data)
        else:
            segments = data
        if save and format == "df":
            segments.to_csv(f'segments_{int(time.time())}.csv', sep='\t')
            if verbose:
                print(
                    f'Saving data in file : {os.getcwd()}{os.sep}segments_{int(time.time())}.csv')
        elif save and format == "raw":
            with open(f"segments_{int(time.time())}.csv", "w") as f:
                f.write(json.dumps(segments, indent=4))
        return segments

    def getSegment(self, segment_id: str = None, full: bool = False, *args) -> dict:
        """
        Get a specific segment from the ID. Returns the object of the segment.
        Arguments:
            segment_id : REQUIRED : the segment id to retrieve.
            full : OPTIONAL : Add all possible options
        Possible args:
            - "reportSuiteName" : string : to retrieve reportSuite attached to the segment
            - "ownerFullName" : string : to retrieve ownerFullName attached to the segment
            - "modified" : string : to retrieve when segment was modified
            - "tags" : string : to retrieve tags attached to the segment
            - "compatibility" : string : to retrieve which tool is compatible
            - "definition" : string : definition of the segment
            - "publishingStatus" : string : status for the segment
            - "definitionLastModified" : string : last definition of the segment
            - "categories" : string : categories of the segment
            - "shares" : string : shares of the segment
        """
        ValidArgs = ["reportSuiteName", "ownerFullName", "modified", "tags", "compatibility",
                     "definition", "publishingStatus", "publishingStatus", "definitionLastModified", "categories", "shares"]
        if segment_id is None:
            raise Exception("Expected a segment id")
        if self.loggingEnabled:
            self.logger.debug(f"Starting getSegment for {segment_id}")
        path = f"/segments/{segment_id}"
        for element in args:
            if element not in ValidArgs:
                args.remove(element)
        params = {'expansion': ','.join(args)}
        if full:
            params = {'expansion': ','.join(ValidArgs)}
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        return res

    def scanSegment(self, segment: Union[str, dict], verbose: bool = False) -> dict:
        """
        Return the dimensions, metrics and reportSuite used and the main scope of the segment.
        Arguments:
            segment : REQUIRED : either the ID of the segment or the full definition.
            verbose : OPTIONAL : print some comment.
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting scanSegment")
        if type(segment) == str:
            if verbose:
                print('retrieving segment definition')
            defSegment = self.getSegment(segment, full=True)
        elif type(segment) == dict:
            defSegment = deepcopy(segment)
            if 'definition' not in defSegment.keys():
                raise KeyError('missing "definition" key ')
            if verbose:
                print('copied segment definition')
        mydef = str(defSegment['definition'])
        dimensions: list = re.findall("'(variables/.+?)'", mydef)
        metrics: list = re.findall("'(metrics/.+?)'", mydef)
        reportSuite = defSegment['rsid']
        scope = re.search("'context': '(.+)'}[^'context']+", mydef)
        try:
            res = {
                'dimensions': set(dimensions) if len(dimensions) > 0 else {},
                'metrics': set(metrics) if len(metrics) > 0 else {},
                'rsid': reportSuite,
                'scope': scope.group(1)
            }
        except:
            res = {
                        'dimensions': set(dimensions) if len(dimensions) > 0 else {},
                        'metrics': set(metrics) if len(metrics) > 0 else {},
                        'rsid': reportSuite,
                        'scope': 'unknown'
                    }
        return res

    def createSegment(self, segmentJSON: dict = None, verbose: bool = False) -> dict:
        """
        Method that creates a new segment based on the dictionary passed to it.
        Arguments:
            segmentJSON : REQUIRED : the dictionary that represents the JSON statement for the segment.
            More information at this address <https://adobedocs.github.io/analytics-2.0-apis/#/segments/segments_createSegment>
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createSegment")
        if segmentJSON is None:
            if verbose:
                print('No segment data has been pushed')
            return None
        data = deepcopy(segmentJSON)
        seg = self.connector.postData(
            self.endpoint_company + self._getSegments,
            data=data,
            headers=self.header
        )
        return seg

    def createSegmentValidate(self, segmentJSON: dict = None, verbose: bool = False) -> object:
        """
        Method that validate a new segment based on the dictionary passed to it.
        Arguments:
            segmentJSON : REQUIRED : the dictionary that represents the JSON statement for the segment.
            More information at this address <https://adobedocs.github.io/analytics-2.0-apis/#/segments/segments_createSegment>
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createSegmentValidate")
        if segmentJSON is None:
            if verbose:
                print('No segment data has been pushed')
            return None
        data = deepcopy(segmentJSON)
        path = "/segments/validate"
        seg = self.connector.postData(self.endpoint_company + path, data=data)
        return seg

    def updateSegment(self, segmentID: str = None, segmentJSON: dict = None, verbose: bool = False) -> object:
        """
        Method that updates a specific segment based on the dictionary passed to it.
        Arguments:
            segmentID : REQUIRED : Segment ID to be updated
            segmentJSON : REQUIRED : the dictionary that represents the JSON statement for the segment.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting updateSegment")
        if segmentJSON is None or segmentID is None:
            if verbose:
                print('No segment or segmentID data has been pushed')
            if self.loggingEnabled:
                self.logger.error(f"No segment or segmentID data has been pushed")
            return None
        data = deepcopy(segmentJSON)
        seg = self.connector.putData(
            self.endpoint_company + self._getSegments + '/' + segmentID,
            data=data,
            headers=self.header
        )
        return seg

    def deleteSegment(self, segmentID: str = None, verbose: bool = False) -> object:
        """
        Method that delete a specific segment based the ID passed.
        Arguments:
            segmentID : REQUIRED : Segment ID to be deleted
        """
        if segmentID is None:
            if verbose:
                print('No segmentID data has been pushed')
            return None
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteSegment for {segmentID}")
        seg = self.connector.deleteData(self.endpoint_company +
                                        self._getSegments + '/' + segmentID, headers=self.header)
        return seg

    def getCalculatedMetrics(
            self,
            name: str = None,
            tagNames: str = None,
            inclType: str = 'all',
            rsids_list: list = None,
            extended_info: bool = False,
            save=False,
            format: str = 'df',
            **kwargs
    ) -> pd.DataFrame:
        """
        Retrieve the list of calculated metrics. Returns a data frame.
        Arguments:
            name : OPTIONAL : Filter to only include calculated metrics that contains the name (str)
            tagNames : OPTIONAL : Filter list to only include calculated metrics that contains one of the tags (string delimited with comma, can be list as well)
            inclType : OPTIONAL : type of calculated Metrics to be retrieved. (str) Possible values:
                - all : Default value (all calculated metrics possibles)
                - shared : shared calculated metrics
                - template : template calculated metrics
            rsid_list : OPTIONAL : Filter list to only include segments tied to specified RSID list (list)
            extended_info : OPTIONAL : additional segment metadata fields to include on response (list)
                additional infos: reportSuiteName,definition, ownerFullName, modified, tags, compatibility
            save : OPTIONAL : If set to True, it will save the info in a csv file (Default False)
            format : OPTIONAL : format of the output. 2 values "df" for dataframe and "raw" for raw json.
        Possible kwargs:
            limit : number of segments retrieved by request. default 500: Limited to 1000 by the AnalyticsAPI.(int)
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getCalculatedMetrics")
        limit = int(kwargs.get('limit', 500))
        params = {'includeType': inclType, 'limit': limit}
        if name is not None:
            params.update({'name': str(name)})
        if tagNames is not None:
            if type(tagNames) == list:
                tagNames = ','.join(tagNames)
            params.update({'tagNames': tagNames})
        if inclType != 'all':
            params['includeType'] = inclType
        if rsids_list is not None:
            if type(rsids_list) == list:
                rsids_list = ','.join(rsids_list)
            params.update({'rsids': rsids_list})
        if extended_info:
            params.update(
                {'expansion': 'reportSuiteName,definition,ownerFullName,modified,tags,categories,compatibility,shares,lastRecordedAccess'})
        metrics = self.connector.getData(self.endpoint_company +
                                         self._getCalcMetrics, params=params)
        self._checkListingPage(metrics, "getCalculatedMetrics")
        data = metrics['content']
        lastPage = metrics['lastPage']
        if not lastPage:  # check if lastpage is inversed of False
            page_nb = 0
            while not lastPage:
                page_nb += 1
                params['page'] = page_nb
                metrics = self.connector.getData(self.endpoint_company +
                                                 self._getCalcMetrics, params=params, headers=self.header)
                self._checkListingPage(metrics, "getCalculatedMetrics", page_nb)
                data += metrics['content']
                lastPage = metrics['lastPage']
        if format == "raw":
            if save:
                with open(f'calculated_metrics_{int(time.time())}.json', 'w') as f:
                    f.write(json.dumps(data, indent=4))
            return data
        df_calc_metrics = pd.DataFrame(data)
        if save:
            df_calc_metrics.to_csv(f'calculated_metrics_{int(time.time())}.csv', sep='\t')
        return df_calc_metrics

    def getCalculatedMetric(self, calculatedMetricId: str = None, full: bool = True) -> dict:
        """
        Return a dictionary on the calculated metrics requested.
        Arguments:
            calculatedMetricId : REQUIRED : The calculated metric ID to be retrieved.
            full : OPTIONAL : additional segment metadata fields to include on response (list)
                additional infos: reportSuiteName,definition, ownerFullName, modified, tags, compatibility
        """
        if calculatedMetricId is None:
            raise ValueError("Require a calculated metrics ID")
        if self.loggingEnabled:
            self.logger.debug(f"starting getCalculatedMetric for {calculatedMetricId}")
        params = {}
        if full:
            params.update(
                {'expansion': 'reportSuiteName,definition,ownerFullName,modified,tags,categories,compatibility'})
        path = f"/calculatedmetrics/{calculatedMetricId}"
        res = self.connector.getData(self.endpoint_company + path, params=params)
        return res

    def scanCalculatedMetric(self, calculatedMetric: Union[str, dict], verbose: bool = False, knownSegments: dict = None) -> dict:
        """
        Return a dictionary of metrics and dimensions used in the calculated metrics.
        Arguments:
            calculatedMetric : REQUIRED : either the ID of the calculated metric or the full definition.
            verbose : OPTIONAL : print some comments.
            knownSegments : OPTIONAL : a dict mapping segment ID to its full segment definition (as returned by
                    getSegments with extended_info=True). When a referenced segment is found in this dict, it is
                    scanned locally instead of triggering a getSegment API call for it.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting scanCalculatedMetric")
        if type(calculatedMetric) == str:
            if verbose:
                print('retrieving calculated metrics definition')
            cm = self.getCalculatedMetric(calculatedMetric, full=True)
        elif type(calculatedMetric) == dict:
            cm = deepcopy(calculatedMetric)
            if 'definition' not in cm.keys():
                raise KeyError('missing "definition" key')
            if verbose:
                print('copied calculated metrics definition')
        mydef = str(cm['definition'])
        segments: list = cm['compatibility'].get('segments', [])
        res = {"dimensions": [], 'metrics': []}
        for segment in segments:
            if verbose:
                print(f"retrieving segment {segment} definition")
            segmentRef = knownSegments.get(segment) if knownSegments is not None else None
            if segmentRef is None or 'definition' not in segmentRef:
                if verbose:
                    print(f"segment {segment} not found in knownSegments (or missing definition), retrieving it via API")
                segmentRef = self.getSegment(segment, full=True)
            try:
                tmp: dict = self.scanSegment(segmentRef)
            except KeyError:
                if verbose:
                    print(f"could not retrieve definition for segment {segment}, skipping it")
                continue
            res['dimensions'] += [dim for dim in tmp['dimensions']]
            res['metrics'] += [met for met in tmp['metrics']]
        metrics: list = re.findall("'(metrics/.+?)'", mydef)
        res['metrics'] += metrics
        res['rsid'] = cm['rsid']
        res['metrics'] = set(res['metrics']) if len(res['metrics']) > 0 else {}
        res['dimensions'] = set(res['dimensions']) if len(res['dimensions']) > 0 else {}
        return res

    def createCalculatedMetric(self, metricJSON: dict = None) -> dict:
        """
        Method that create a specific calculated metric based on the dictionary passed to it.
        Arguments:
            metricJSON : REQUIRED : Calculated Metrics information to create. (Required: name, definition, rsid)
            More information can be found at this address https://adobedocs.github.io/analytics-2.0-apis/#/calculatedmetrics/calculatedmetrics_createCalculatedMetric
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createCalculatedMetric")
        if metricJSON is None or type(metricJSON) != dict:
            if self.loggingEnabled:
                self.logger.error(f'Expected a dictionary to create the calculated metrics')
            raise Exception(
                "Expected a dictionary to create the calculated metrics")
        if 'name' not in metricJSON.keys() or 'definition' not in metricJSON.keys() or 'rsid' not in metricJSON.keys():
            if self.loggingEnabled:
                self.logger.error(f'Expected "name", "definition" and "rsid" in the data')
            raise KeyError(
                'Expected "name", "definition" and "rsid" in the data')
        cm = self.connector.postData(self.endpoint_company +
                                     self._getCalcMetrics, headers=self.header, data=metricJSON)
        return cm

    def createCalculatedMetricValidate(self, metricJSON: dict = None) -> dict:
        """
        Method that validate a specific calculated metrics definition based on the dictionary passed to it.
        Arguments:
            metricJSON : REQUIRED : Calculated Metrics information to create. (Required: name, definition, rsid)
            More information can be found at this address https://adobedocs.github.io/analytics-2.0-apis/#/calculatedmetrics/calculatedmetrics_createCalculatedMetric
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createCalculatedMetricValidate")
        if metricJSON is None or type(metricJSON) != dict:
            raise Exception(
                "Expected a dictionary to create the calculated metrics")
        if 'name' not in metricJSON.keys() or 'definition' not in metricJSON.keys() or 'rsid' not in metricJSON.keys():
            if self.loggingEnabled:
                self.logger.error(f'Expected "name", "definition" and "rsid" in the data')
            raise KeyError(
                'Expected "name", "definition" and "rsid" in the data')
        path = "/calculatedmetrics/validate"
        cm = self.connector.postData(self.endpoint_company + path, data=metricJSON)
        return cm

    def updateCalculatedMetric(self, calcID: str = None, calcJSON: dict = None, verbose: bool = False) -> object:
        """
        Method that updates a specific Calculated Metrics based on the dictionary passed to it.
        Arguments:
            calcID : REQUIRED : Calculated Metric ID to be updated
            calcJSON : REQUIRED : the dictionary that represents the JSON statement for the calculated metric.
        """
        if calcJSON is None or calcID is None:
            if verbose:
                print('No calcMetric or calcMetric JSON data has been passed')
            return None
        if self.loggingEnabled:
            self.logger.debug(f"starting updateCalculatedMetric for {calcID}")
        data = deepcopy(calcJSON)
        cm = self.connector.putData(
            self.endpoint_company + self._getCalcMetrics + '/' + calcID,
            data=data,
            headers=self.header
        )
        return cm

    def deleteCalculatedMetric(self, calcID: str = None, verbose: bool = False) -> object:
        """
        Method that delete a specific calculated metrics based on the id passed..
        Arguments:
            calcID : REQUIRED : Calculated Metrics ID to be deleted
        """
        if calcID is None:
            if verbose:
                print('No calculated metrics data has been passed')
            return None
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteCalculatedMetric for {calcID}")
        cm = self.connector.deleteData(
            self.endpoint_company + self._getCalcMetrics + '/' + calcID,
            headers=self.header
        )
        return cm

    def getDateRanges(self, extended_info: bool = False, 
                      save: bool = False, 
                      includeType: str = 'all',
                      format:str='df', 
                      verbose: bool = False,
                      **kwargs) -> JsonListOrDataFrameType:
        """
        Get the list of date ranges available for the user.
        Arguments:
            extended_info : OPTIONAL : additional segment metadata fields to include on response
                additional infos: reportSuiteName, ownerFullName, modified, tags, compatibility, definition
            save : OPTIONAL : If set to True, it will save the info in a csv file (Default False)
            includeType : Include additional date ranges not owned by user. The "all" option takes precedence over "shared"
                Possible values are all, shared, templates. You can add all of them as comma separated string.
            format : OPTIONAL : By default "df" to return a dataframe. Possible option: "raw"
        Possible kwargs:
            limit : number of segments retrieved by request. default 500: Limited to 1000 by the AnalyticsAPI.
            full : Boolean : Doesn't shrink the number of columns if set to true
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDateRanges")
        limit = int(kwargs.get('limit', 500))
        includeType = includeType.split(',')
        params = {'limit': limit, 'includeType': includeType}
        if extended_info:
            params.update(
                {'expansion': 'definition,ownerFullName,modified,tags'})
        all_data = []
        page = params.get('page', 0)
        while True:
            params['page'] = page
            dateRanges = self.connector.getData(
                self.endpoint_company + self._getDateRanges,
                params=params,
                headers=self.header,
                verbose=verbose
            )
            all_data.extend(dateRanges['content'])
            if dateRanges.get('lastPage', True):
                break
            page += 1
        if format == 'raw':
            return all_data
        df_dates = pd.DataFrame(all_data)
        if save:
            df_dates.to_csv('date_range.csv', index=False)
        return df_dates

    
    def createDateRange(self, dateRangeJSON: dict = None, verbose: bool = False) -> dict:
        """
        Create a date range based on the dictionary passed to it.
        Arguments:
            dateRangeJSON : REQUIRED : the dictionary that represents the JSON statement for the date Range.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createDateRange")
        if dateRangeJSON is None:
            if verbose:
                print('No date range data has been pushed')
            return None
        data = deepcopy(dateRangeJSON)
        dr = self.connector.postData(
            self.endpoint_company + self._getDateRanges,
            data=data,
        )
        return dr

    def getDateRange(self, dateRangeID: str = None) -> dict:
        """
        Get a specific Data Range based on the ID
        Arguments:
            dateRangeID : REQUIRED : the date range ID to be retrieved.
        """
        if dateRangeID is None:
            raise ValueError("No date range ID has been passed")
        if self.loggingEnabled:
            self.logger.debug(f"starting getDateRange with ID: {dateRangeID}")
        params = {
            "expansion": "definition,ownerFullName,modified,tags"
        }
        dr = self.connector.getData(
            self.endpoint_company + f"{self._getDateRanges}/{dateRangeID}",
            params=params
        )
        return dr

    def updateDateRange(self, dateRangeID: str = None, dateRangeJSON: dict = None) -> dict:
        """
        Method that updates a specific Date Range based on the dictionary passed to it.
        Arguments:
            dateRangeID : REQUIRED : Date Range ID to be updated
            dateRangeJSON : REQUIRED : the dictionary that represents the JSON statement for the date Range.
        """
        if dateRangeJSON is None or dateRangeID is None:
            raise ValueError("No date range or date range JSON data have been passed")
        if self.loggingEnabled:
            self.logger.debug(f"starting updateDateRange")
        data = deepcopy(dateRangeJSON)
        dr = self.connector.putData(
            self.endpoint_company + self._getDateRanges + '/' + dateRangeID,
            data=data,
            headers=self.header
        )
        return dr

    def deleteDateRange(self, dateRangeID: str = None, verbose: bool = False) -> object:
        """
        Method that deletes a specific date Range based on the id passed.
        Arguments:
            dateRangeID : REQUIRED : ID of Date Range  to be deleted
        """
        if dateRangeID is None:
            if verbose:
                print('No Date Range ID has been pushed')
            return None
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteDateRange for {dateRangeID}")
        response = self.connector.deleteData(
            self.endpoint_company + self._getDateRanges + '/' + dateRangeID,
            headers=self.header
        )
        return response

    def getCalculatedFunctions(self, **kwargs) -> pd.DataFrame:
        """
        Returns the calculated metrics functions.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getCalculatedFunctions")
        path = "/calculatedmetrics/functions"
        limit = int(kwargs.get('limit', 500))
        params = {'limit': limit}
        funcs = self.connector.getData(
            self.endpoint_company + path,
            params=params,
            headers=self.header
        )
        df = pd.DataFrame(funcs)
        return df

    def getTags(self, limit: int = 100, **kwargs) -> list:
        """
        Return the list of tags
        Arguments:
            limit : OPTIONAL : Amount of tag to be returned by request. Default 100
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getTags")
        path = "/componentmetadata/tags"
        params = {'limit': limit}
        if kwargs.get('page', False):
            params['page'] = kwargs.get('page', 0)
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        data = res['content']
        if not res['lastPage']:
            page = res['number'] + 1
            data += self.getTags(limit=limit, page=page)
        return data

    def getTag(self, tagId: str = None) -> dict:
        """
        Return the a tag by its ID.
        Arguments:
            tagId : REQUIRED : the Tag ID to be retrieved.
        """
        if tagId is None:
            raise Exception("Require a tag ID for this method.")
        if self.loggingEnabled:
            self.logger.debug(f"starting getTag for {tagId}")
        path = f"/componentmetadata/tags/{tagId}"
        res = self.connector.getData(self.endpoint_company + path, headers=self.header)
        return res

    def getComponentTagName(self, tagNames: str = None, componentType: str = None) -> dict:
        """
        Given a comma separated list of tag names, return component ids associated with them.
        Arguments:
            tagNames : REQUIRED : Comma separated list of tag names.
            componentType : REQUIRED : The component type to operate on.
                Available values : segment, dashboard, bookmark, calculatedMetric, project, dateRange, metric, dimension, virtualReportSuite, scheduledJob, alert, classificationSet
        """
        path = "/componentmetadata/tags/tagnames"
        if tagNames is None:
            raise Exception("Requires tag names to be provided")
        if self.loggingEnabled:
            self.logger.debug(f"starting getComponentTagName for {tagNames}")
        if componentType is None:
            raise Exception("Requires a Component Type to be provided")
        params = {
            "tagNames": tagNames,
            "componentType": componentType
        }
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        return res

    def searchComponentsTags(self, componentType: str = None, componentIds: list = None) -> dict:
        """
        Search for the tags of a list of component by their ids.
        Arguments:
            componentType : REQUIRED : The component type to use in the search.
                Available values : segment, dashboard, bookmark, calculatedMetric, project, dateRange, metric, dimension, virtualReportSuite, scheduledJob, alert, classificationSet
            componentIds : REQUIRED : List of components Ids to use.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting searchComponentsTags")
        if componentType is None:
            raise Exception("ComponentType is required")
        if componentIds is None or type(componentIds) != list:
            raise Exception("componentIds is required as a list of ids")
        path = "/componentmetadata/tags/component/search"
        obj = {
            "componentType": componentType,
            "componentIds": componentIds
        }
        if self.loggingEnabled:
            self.logger.debug(f"params {obj}")
        res = self.connector.postData(self.endpoint_company + path, data=obj, headers=self.header)
        return res

    def createTags(self, data: list = None) -> dict:
        """
        Create a new tag and applies that new tag to the passed components.
        Arguments:
            data : REQUIRED : list of the tag to be created with their component relation.

        Example of data :
        [
            {
                "id": 0,
                "name": "string",
                "description": "string",
                "components": [
                {
                    "componentType": "string",
                    "componentId": "string",
                    "tags": [
                    "Unknown Type: Tag"
                    ]
                }
                ]
            }
        ]

        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createTags")
        if data is None:
            raise Exception("Requires a list of tags to be created")
        path = "​/componentmetadata​/tags"
        if self.loggingEnabled:
            self.logger.debug(f"data: {data}")
        res = self.connector.postData(self.endpoint_company + path, data=data, headers=self.header)
        return res

    def deleteTags(self, componentType: str = None, componentIds: str = None) -> str:
        """
        Delete all tags from the component Type and the component ids specified.
        Arguments:
            componentIds : REQUIRED : the Comma-separated list of componentIds to operate on.
            componentType : REQUIRED : The component type to operate on.
                Available values : segment, dashboard, bookmark, calculatedMetric, project, dateRange, metric, dimension, virtualReportSuite, scheduledJob, alert, classificationSet
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteTags")
        if componentType is None:
            raise Exception("require a component type")
        if componentIds is None:
            raise Exception("require component ID(s)")
        path = "/componentmetadata/tags"
        params = {
            "componentType": componentType,
            "componentIds": componentIds
        }
        res = self.connector.deleteData(self.endpoint_company + path, params=params, headers=self.header)
        return res

    def deleteTag(self, tagId: str = None) -> str:
        """
        Delete a Tag based on its id.
        Arguments:
            tagId : REQUIRED : The tag ID to be deleted.
        """
        if tagId is None:
            raise Exception("A tag ID is required")
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteTag for {tagId}")
        path = "​/componentmetadata​/tags​/{tagId}"
        res = self.connector.deleteData(self.endpoint_company + path, headers=self.header)
        return res

    def getComponentTags(self, componentId: str = None, componentType: str = None) -> list:
        """
        Given a componentId, return all tags associated with that component.
        Arguments:
            componentId : REQUIRED : The componentId to operate on. Currently this is just the segmentId.
            componentType : REQUIRED : The component type to operate on.
                segment, dashboard, bookmark, calculatedMetric, project, dateRange, metric, dimension, virtualReportSuite, scheduledJob, alert, classificationSet
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getComponentTags")
        path = "/componentmetadata/tags/search"
        if componentType is None:
            raise Exception("require a component type")
        if componentId is None:
            raise Exception("require a component ID")
        params = {"componentId": componentId, "componentType": componentType}
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        return res

    def updateComponentTags(self, data: list = None):
        """
        Overwrite the component Tags with the list send.
        Arguments:
            data : REQUIRED : list of the components to be udpated with their respective list of tag names.

        Object looks like the following:
        [
            {
                "componentType": "string",
                "componentId": "string",
                "tags": [
                    "Unknown Type: Tag"
                ]
            }
        ]
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting updateComponentTags")
        if data is None or type(data) != list:
            raise Exception("require list of update to be sent.")
        path = "/componentmetadata/tags/tagitems"
        res = self.connector.putData(self.endpoint_company + path, data=data, headers=self.header)
        return res

    def _warnUnofficialEndpoint(self, showWarning: bool = True) -> None:
        if showWarning:
            warnings.warn(
                "Unofficial endpoints and may change or break at any moment.",
                UserWarning,
                stacklevel=3
            )

    def _getSchedulerEndpoint(self) -> str:
        """
        Return the base URL of the Scheduler API (scheduled projects and delivery settings).
        Adobe retired the former endpoint (https://analytics.adobe.io/api/{companyId}/scheduler/scheduler/...),
        which now returns 404. The replacement lives on the data processing center (DPC) specific host
        https://analytics.{dpc}.appsvc.an.adobe.com/analytics/1.0/scheduler and accepts the same OAuth headers.
        The DPC of the company (e.g. "lon", "pnw", "sin") is read once from the discovery endpoint and cached.
        You can override the endpoint by setting the `schedulerEndpoint` attribute.
        """
        if self.schedulerEndpoint is not None:
            return self.schedulerEndpoint
        res = self.connector.getData("https://analytics.adobe.io/discovery/me", headers=self.header)
        dpc = None
        for org in res.get("imsOrgs", []) if isinstance(res, dict) else []:
            for company in org.get("companies", []):
                if company.get("globalCompanyId") == self.company_id:
                    dpc = company.get("dpc")
        if dpc is None:
            if self.loggingEnabled:
                self.logger.error(f"Could not find DPC for company {self.company_id}: {res}")
            raise Exception(f"Could not determine the data processing center (dpc) of company {self.company_id} "
                            f"via the discovery endpoint. Set the `schedulerEndpoint` attribute manually.")
        self.schedulerEndpoint = f"https://analytics.{dpc}.appsvc.an.adobe.com/analytics/1.0/scheduler"
        if self.loggingEnabled:
            self.logger.debug(f"Scheduler endpoint resolved to {self.schedulerEndpoint}")
        return self.schedulerEndpoint

    def getScheduledJobs(self, includeType: str = "all", full: bool = True, limit: int = 1000, format: str = "df",
                         verbose: bool = False, *, showWarning: bool = True) -> JsonListOrDataFrameType:
        """
        Get Scheduled Projects. You can retrieve the projectID out of the tasks column to see for which workspace a schedule
        Arguments:
            includeType : OPTIONAL : By default gets all non-expired or deleted projects. (default "all")
                You can specify e.g. "all,shared,expired,deleted" to get more.
                Active schedules always get exported,so you need to use the `rsLocalExpirationTime` parameter in the `schedule` column to e.g. see which schedules are expired
            full : OPTIONAL : By default True. It returns the following additional information "ownerFullName,groups,tags,sharesFullName,modified,favorite,approved,scheduledItemName,scheduledUsersFullNames,deletedReason"
            limit : OPTIONAL : Number of element retrieved by request (default max 1000)
            format : OPTIONAL : Define the format you want to output the result. Default "df" for dataframe, other option "raw"
            verbose: OPTIONAL : set to True for debug output
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        self._warnUnofficialEndpoint(showWarning)
        if self.loggingEnabled:
            self.logger.debug(f"starting getScheduledJobs")
        params = {"includeType": includeType,
                  "pagination": True,
                  "locale": "en_US",
                  "page": 0,
                  "limit": limit
                  }
        if full is True:
            params[
                "expansion"] = "ownerFullName,groups,tags,sharesFullName,modified,favorite,approved,scheduledItemName,scheduledUsersFullNames,deletedReason"
        path = "/scheduledjobs/"
        if verbose:
            print(f"Getting Scheduled Jobs with Parameters {params}")
        res = self.connector.getData(self._getSchedulerEndpoint() + path, params=params, headers=self.header)
        if res.get("content") is None:
            raise Exception(f"Scheduled Job had no content in response. Parameters were: {params}")
        # get Scheduled Jobs data into Data Frame
        data = res.get("content")
        last_page = res.get("lastPage", True)
        total_el = res.get("totalElements")
        number_el = res.get("numberOfElements")
        if verbose:
            print(f"Last Page {last_page}, total elements: {total_el}, number_el: {number_el}")
        # iterate through pages if not on last page yet
        while last_page == False:
            if verbose:
                print(f"last_page is {last_page}, next round")
            params["page"] += 1
            res = self.connector.getData(self._getSchedulerEndpoint() + path, params=params, headers=self.header)
            data += res.get("content")
            last_page = res.get("lastPage", True)
        if format == "df":
            df = pd.DataFrame(data)
            return df
        return data

    def getScheduledJob(self, scheduleId: str = None, *, showWarning: bool = True) -> dict:
        """
        Return a scheduled project definition.
        Arguments:
            scheduleId : REQUIRED : Schedule project ID
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        if scheduleId is None:
            raise ValueError("A schedule ID is required")
        self._warnUnofficialEndpoint(showWarning)
        if self.loggingEnabled:
            self.logger.debug(f"starting getScheduledJob with ID: {scheduleId}")
        path = f"/scheduledjobs/{scheduleId}"
        params = {
            'expansion': 'modified,favorite,approved,tags,shares,sharesFullName,reportSuiteName,schedule,triggerObject,tasks,deliverySetting'}
        res = self.connector.getData(self._getSchedulerEndpoint() + path, params=params)
        return res

    def createScheduledJob(self, projectId: str = None, type: str = "pdf", schedule: dict = None, loginIds: list = None,
                           emails: list = None, groupIds: list = None, width: int = None, *,
                           showWarning: bool = True) -> dict:
        """
        Creates a schedule job based on the information provided as arguments.
        Expiration will be in one year by default.
        Arguments:
            projectId : REQUIRED : The workspace project ID to send.
            type : REQUIRED : how to send the project, default "pdf"
            schedule : REQUIRED : object to specify the schedule used.
                example: {
                            "hour": 10,
                            "minute": 45,
                            "second": 25,
                            "interval": 1,
                            "type": "daily"
                        }
                        {
                            'type': 'weekly',
                            'second': 53,
                            'minute': 0,
                            'hour': 8,
                            'daysOfWeek': [2],
                            'interval': 1
                        }
                        {
                            'type': 'monthly',
                            'second': 53,
                            'minute': 30,
                            'hour': 16,
                            'dayOfMonth': 21,
                            'interval': 1
                        }
            loginIds : REQUIRED : A list of login ID of the users that are recipient of the report. It can be retrieved by the getUsers method.
            emails : OPTIONAL : If users are not registered in AA, you can specify a list of email addresses.
            groupIds : OPTIONAL : Group Id to send the report to.
            width : OPTIONAL : width of the report to be sent. (Minimum 800)
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        self._warnUnofficialEndpoint(showWarning)
        if self.loggingEnabled:
            self.logger.debug(f"starting createScheduleJob")
        path = f"/scheduledjobs/"
        dateNow = datetime.datetime.now()
        nowDateTime = datetime.datetime.isoformat(dateNow, timespec='seconds')
        futureDate = datetime.datetime.isoformat(dateNow.replace(dateNow.year + 1), timespec='seconds')
        deliveryId_res = self.createDeliverySetting(loginIds=loginIds, emails=emails, groupIds=groupIds,
                                showWarning=False)
        deliveryId = deliveryId_res.get('id', '')
        if deliveryId == "":
            if self.loggingEnabled:
                self.logger.error(f"erro creating the delivery ID")
                self.logger.error(json.dumps(deliveryId_res))
            raise Exception("Error creating the delivery ID")
        me = self.getUserMe()
        projectDetail = self.getProject(projectId)
        data = {
            "approved": False,
            "complexity": {},
            "curatedItem": False,
            "description": "",
            "favorite": False,
            "hidden": False,
            "internal": False,
            "intrinsicIdentity": False,
            "isDeleted": False,
            "isDisabled": False,
            "locale": "en_US",
            "noAccess": False,
            "template": False,
            "version": "1.0.1",
            "rsid": projectDetail.get('rsid', ''),
            "schedule": {
                "rsLocalStartTime": nowDateTime,
                "rsLocalExpirationTime": futureDate,
                "triggerObject": schedule
            },
            "tasks": [
                {
                    "tasktype": "generate",
                    "tasksubtype": "analysisworkspace",
                    "requestParams": {
                        "artifacts": [type],
                        "imsOrgId": self.connector.config['org_id'],
                        "imsUserId": me.get('imsUserId', ''),
                        "imsUserName": "API",
                        "projectId": projectDetail.get('id'),
                        "projectName": projectDetail.get('name')
                    }
                },
                {
                    "tasktype": "deliver",
                    "artifactType": type,
                    "deliverySettingId": deliveryId,
                }
            ]
        }
        if width is not None and width >= 800:
            data['tasks'][0]['requestParams']['width'] = width
        res = self.connector.postData(self._getSchedulerEndpoint() + path, data=data)
        return res

    def updateScheduledJob(self, scheduleId: str = None, scheduleObj: dict = None, *, showWarning: bool = True) -> dict:
        """
        Update a schedule Job based on its id and the definition attached to it.
        Arguments:
            scheduleId : REQUIRED : the jobs to be updated.
            scheduleObj : REQUIRED : The object to replace the current definition.
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        if scheduleId is None:
            raise ValueError("A schedule ID is required")
        if scheduleObj is None:
            raise ValueError('A schedule Object is required')
        self._warnUnofficialEndpoint(showWarning)
        if self.loggingEnabled:
            self.logger.debug(f"starting updateScheduleJob with ID: {scheduleId}")
        path = f"/scheduledjobs/{scheduleId}"
        res = self.connector.putData(self._getSchedulerEndpoint() + path, data=scheduleObj)
        return res

    def deleteScheduledJob(self, scheduleId: str = None, *, showWarning: bool = True) -> dict:
        """
        Delete a schedule project based on its ID.
        Arguments:
            scheduleId : REQUIRED : the schedule ID to be deleted.
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        if scheduleId is None:
            raise Exception("A schedule ID is required for deletion")
        self._warnUnofficialEndpoint(showWarning)
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteScheduleJob with ID: {scheduleId}")
        path = f"/scheduledjobs/{scheduleId}"
        res = self.connector.deleteData(self._getSchedulerEndpoint() + path)
        return res

    def getDeliverySettings(self, *, showWarning: bool = True) -> list:
        """
        Return a list of delivery settings.
        Arguments:
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        self._warnUnofficialEndpoint(showWarning)
        path = f"/deliverysettings/"
        params = {'expansion': 'definition', "limit": 1000}  # the API caps page size at 1000
        lastPage = False
        page_nb = 0
        data = []
        while lastPage != True:
            params['page'] = page_nb
            res = self.connector.getData(self._getSchedulerEndpoint() + path, params=params)
            data += res.get('content', [])
            if len(res.get('content', [])) == params["limit"]:
                lastPage = False
            else:
                lastPage = True
            page_nb += 1
        return data

    def getDeliverySetting(self, deliverySettingId: str = None, *, showWarning: bool = True) -> dict:
        """
        Retrieve the delivery setting from a scheduled project.
        Argument:
            deliverySettingId : REQUIRED : The delivery setting ID of the scheduled project.
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        self._warnUnofficialEndpoint(showWarning)
        path = f"/deliverysettings/{deliverySettingId}/"
        params = {'expansion': 'definition'}
        res = self.connector.getData(self._getSchedulerEndpoint() + path, params=params)
        return res

    def createDeliverySetting(self, loginIds: list = None, emails: list = None, groupIds: list = None, *,
                              showWarning: bool = True) -> dict:
        """
        Create a delivery setting for a specific scheduled project.
        Automatically used when using `createScheduleJob`.
        Arguments:
            loginIds : REQUIRED : List of login ID to send the scheduled project to. Can be retrieved by the getUsers method.
            emails : OPTIONAL : In case the recipient are not in the analytics interface.
            groupIds : OPTIONAL : List of group ID to send the scheduled project to.
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        self._warnUnofficialEndpoint(showWarning)
        path = f"/deliverysettings/"
        if loginIds is None:
            loginIds = []
        if emails is None:
            emails = []
        if groupIds is None:
            groupIds = []
        data = {
            "definition": {
                "allAdmins": False,
                "emailAddresses": emails,
                "groupIds": groupIds,
                "loginIds": loginIds,
                "type": "email"
            },
            "name": "email-aanalytics2"
        }
        res = self.connector.postData(self._getSchedulerEndpoint() + path, data=data)
        return res

    def updateDeliverySetting(self, deliveryId: str = None, loginIds: list = None, emails: list = None,
                              groupIds: list = None, *, showWarning: bool = True) -> dict:
        """
        Create a delivery setting for a specific scheduled project.
        Automatically created for email setting.
        Arguments:
            deliveryId : REQUIRED : the delivery setting ID to be updated
            loginIds : REQUIRED : List of login ID to send the scheduled project to. Can be retrieved by the getUsers method.
            emails : OPTIONAL : In case the recipient are not in the analytics interface.
            groupIds : OPTIONAL : List of group ID to send the scheduled project to.
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        if deliveryId is None:
            raise ValueError("Require a delivery setting ID")
        self._warnUnofficialEndpoint(showWarning)
        path = f"/deliverysettings/{deliveryId}"
        if loginIds is None:
            loginIds = []
        if emails is None:
            emails = []
        if groupIds is None:
            groupIds = []
        data = {
            "definition": {
                "allAdmins": False,
                "emailAddresses": emails,
                "groupIds": groupIds,
                "loginIds": loginIds,
                "type": "email"
            },
            "name": "email-aanalytics2"
        }
        res = self.connector.putData(self._getSchedulerEndpoint() + path, data=data)
        return res

    def deleteDeliverySetting(self, deliveryId: str = None, *, showWarning: bool = True) -> dict:
        """
        Delete a delivery setting based on the ID passed.
        Arguments:
            deliveryId : REQUIRED : The delivery setting ID to be deleted.
            showWarning : OPTIONAL : Set to False to suppress the unofficial endpoint warning. Default True.
        """
        if deliveryId is None:
            raise ValueError("Require a delivery setting ID")
        self._warnUnofficialEndpoint(showWarning)
        path = f"/deliverysettings/{deliveryId}"
        res = self.connector.deleteData(self._getSchedulerEndpoint() + path)
        return res

    def getProjects(self, includeType: str = 'all', full: bool = False, expansion: str = None, limit: int = None,
                    includeShared: bool = False, includeTemplate: bool = False, format: str = 'df', cache: bool = False,
                    save: bool = False) -> JsonListOrDataFrameType:
        """
        Returns the list of projects through either a dataframe or a list.
        Arguments:
            includeType : OPTIONAL : type of projects to be retrieved.(str) Possible values: 
                - all : Default value (all projects possibles)
                - shared : shared projects
            full : OPTIONAL : if set to True, returns all information about projects.
            expansion : OPTIONAL : if set, limits the request to the listed expansion parameters
            limit : OPTIONAL : Limit the number of result returned.
            includeShared : OPTIONAL : If full is set to False, you can retrieve only information about sharing.
            includeTemplate: OPTIONAL : If full is set to False, you can add information about template here.
            format : OPTIONAL : format : OPTIONAL : format of the output. 2 values "df" for dataframe (default) and "raw" for raw json.
            cache : OPTIONAL : Boolean in case you want to cache the result in the "listProjectIds" attribute.
            save : OPTIONAL : If set to True, it will save the info in a csv file (bool : default False)
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getProjects")
        path = "/projects"
        params = {"includeType": includeType}
        if full:
            params[
                "expansion"] = 'reportSuiteName,ownerFullName,tags,shares,sharesFullName,modified,lastRecordedAccess,favorite,approved,companyTemplate,externalReferences,accessLevel,usageSummary,complexity'
        else:
            params["expansion"] = "ownerFullName,modified"
            if includeShared:
                params["expansion"] += ',shares,sharesFullName'
            if includeTemplate:
                params["expansion"] += ',companyTemplate'
        if expansion is not None:
            # override the default expansion values in case an explicit expansion parameter is present
            params["expansion"] = expansion
        if limit is not None:
            params['limit'] = limit
        if self.loggingEnabled:
            self.logger.debug(f"params: {params}")
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        if cache:
            self.listProjectIds = res
        if format == "raw":
            if save:
                with open('projects.json', 'w') as f:
                    f.write(json.dumps(res, indent=2))
            return res
        if isinstance(res, dict):
            # The API sends an error body (a dict) instead of a list of projects, for
            # example when the user lacks access. pd.DataFrame() on that dict fails with
            # "If using all scalar values, you must pass an index", which hides the cause.
            code = res.get("errorCode") or res.get("error_code") or res.get("statusCode")
            description = res.get("errorDescription") or res.get("message") or res.get("error")
            raise ValueError(
                f"getProjects did not return a list of projects. The API returned: {code}: {description}. "
                'Use format="raw" to see the full response.'
            )
        df = pd.DataFrame(res)
        if df.empty == False:
            df['created'] = pd.to_datetime(df['created'], format='%Y-%m-%dT%H:%M:%SZ')
            df['modified'] = pd.to_datetime(df['modified'], format='%Y-%m-%dT%H:%M:%SZ')
            if 'complexity' in df.columns:
                df['longestDateRangeDays'] = df['complexity'].apply(lambda x : x.get('longestDateRangeDays') if type(x)==dict else None)
                df['estimatedQueryCount'] = df['complexity'].apply(lambda x : x.get('estimatedQueryCount') if type(x)==dict else None)
        if save:
            df.to_csv(f'projects_{int(time.time())}.csv', index=False)
        return df

    def getProject(self, projectId: str = None, projectClass: bool = False, rsidSuffix: bool = False, retry: int = 0,
                   cache: bool = False, verbose: bool = False) -> Union[dict, Project]:
        """
        Return the dictionary of the project information and its definition.
        It will return a dictionary or a Project class.
        The project detail will be saved as Project class in the projectsDetails class attribute.
        Arguments:
            projectId : REQUIRED : the project ID to be retrieved.
            projectClass : OPTIONAL : if set to True. Returns a class of the project with prefiltered information
            rsidSuffix : OPTIONAL : if set to True, returns project class with rsid as suffic to dimensions and metrics.
            retry : OPTIONAL : If you want to retry the request if it fails. Specify number of retry (0 default)
            cache : OPTIONAL : If you want to cache the result as Project class in the "projectsDetails" attribute.
            verbose : OPTIONAL : If you wish to have logs of status
        """
        if projectId is None:
            raise Exception("Requires a projectId parameter")
        params = {
            'expansion': 'definition,ownerFullName,modified,favorite,approved,tags,shares,sharesFullName,reportSuiteName,companyTemplate,accessLevel'}
        path = f"/projects/{projectId}"
        if self.loggingEnabled:
            self.logger.debug(f"starting getProject for {projectId}")
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header, retry=retry,
                                     verbose=verbose)
        if projectClass:
            if self.loggingEnabled:
                self.logger.info(f"building an instance of Project class")
            myProject = Project(res, rsidSuffix=rsidSuffix)
            return myProject
        if cache:
            if self.loggingEnabled:
                self.logger.info(f"caching the project as Project class")
            try:
                self.projectsDetails[projectId] = Project(res)
            except:
                if verbose:
                    print('WARNING : Cannot convert Project to Project class')
                if self.loggingEnabled:
                    self.logger.warning(f"Cannot convert Project to Project class")
        return res

    def getAllProjectDetails(self, projects: JsonListOrDataFrameType = None, filterNameProject: str = None,
                             filterNameOwner: str = None, useAttribute: bool = True, cache: bool = False,
                             rsidSuffix: bool = False, output: str = "dict", verbose: bool = False) -> dict:
        """
        Retrieve all projects details. You can either pass the list of dataframe returned from the getProjects methods and some filters.
        Returns a dict of ProjectId and the value is the Project class for analysis.
        Arguments:
            projects : OPTIONAL : Takes the type of object returned from the getProjects (all data - not only the ID).
                    If None is provided and you never ran the getProjects method, we will call the getProjects method and retrieve the elements.
                    Otherwise you can pass either a limited list of elements that you want to check details for.
            filterNameProject : OPTIONAL : If you want to retrieve project details for project with a specific string in their name.
            filterNameOwner : OPTIONAL : If you want to retrieve project details for project with an owner having a specific name.
            useAttribute : OPTIONAL : True by default, it will use the projectList saved in the listProjectIds attribute.
                If you want to start from scratch on the retrieval process of your projects.
            rsidSuffix : OPTIONAL : If you want to add rsid as suffix of metrics and dimensions (::rsid)
            cache : OPTIONAL : If you want to cache the different elements retrieved for future usage.
            output : OPTIONAL : If you want to return a "list" or "dict" from this method. (default "dict")
            verbose : OPTIONAL : Set to True to print information.
        Not using filter may end up taking a while to retrieve the information.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getAllProjectDetails")
        ## if no project data
        if projects is None:
            if self.loggingEnabled:
                self.logger.debug(f"No projects passed")
            if len(self.listProjectIds) > 0 and useAttribute:
                fullProjectIds = self.listProjectIds
            else:
                fullProjectIds = self.getProjects(format='raw', cache=cache)
        ## if project data is passed
        elif projects is not None:
            if self.loggingEnabled:
                self.logger.debug(f"projects passed")
            if isinstance(projects, pd.DataFrame):
                fullProjectIds = projects.to_dict(orient='records')
            elif isinstance(projects, list):
                fullProjectIds = (proj['id'] for proj in projects)
        if filterNameProject is not None:
            if self.loggingEnabled:
                self.logger.debug(f"filterNameProject passed")
            fullProjectIds = [project for project in fullProjectIds if filterNameProject in project['name']]
        if filterNameOwner is not None:
            if self.loggingEnabled:
                self.logger.debug(f"filterNameOwner passed")
            fullProjectIds = [project for project in fullProjectIds if
                              filterNameOwner in project['owner'].get('name', '')]
        if verbose:
            print(f'{len(fullProjectIds)} project details to retrieve')
            print(f"estimated time required : {int(len(fullProjectIds) / 60)} minutes")
        if self.loggingEnabled:
            self.logger.debug(f'{len(fullProjectIds)} project details to retrieve')
        projectIds = (project['id'] for project in fullProjectIds)
        projectsDetails = {projectId: self.getProject(projectId, projectClass=True, rsidSuffix=rsidSuffix) for projectId
                           in projectIds}
        if filterNameProject is None and filterNameOwner is None:
            self.projectsDetails = projectsDetails
        if output == "list":
            list_projectsDetails = [projectsDetails[key] for key in projectsDetails]
            return list_projectsDetails
        return projectsDetails

    def deleteProject(self, projectId: str = None) -> dict:
        """
        Delete the project specified by its ID.
        Arguments:
            projectId : REQUIRED : the project ID to be deleted.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteProject")
        if projectId is None:
            raise Exception("Requires a projectId parameter")
        path = f"/projects/{projectId}"
        res = self.connector.deleteData(self.endpoint_company + path, headers=self.header)
        return res

    def validateProject(self, projectObj: dict = None) -> dict:
        """
        Validate a project definition based on the definition passed.
        Arguments:
            projectObj : REQUIRED : the dictionary that represents the Workspace definition.
                requires the following elements: name,description,rsid, definition, owner
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting validateProject")
        if projectObj is None and type(projectObj) != dict:
            raise Exception("Requires a projectObj data to be sent to the server.")
        if 'project' in projectObj.keys():
            rsid = projectObj['project'].get('rsid', None)
        else:
            rsid = projectObj.get('rsid', None)
            projectObj = {'project': projectObj}
        if rsid is None:
            raise Exception("Could not find a rsid parameter in your project definition")
        path = "/projects/validate"
        params = {'rsid': rsid}
        res = self.connector.postData(self.endpoint_company + path, data=projectObj, headers=self.header, params=params)
        return res

    def updateProject(self, projectId: str = None, projectObj: dict = None) -> dict:
        """
        Update your project with the new object placed as parameter.
        Arguments:
            projectId : REQUIRED : the project ID to be updated.
            projectObj : REQUIRED : the dictionary to replace the previous Workspace.
                requires the following elements: name,description,rsid, definition, owner
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting updateProject")
        if projectId is None:
            raise Exception("Requires a projectId parameter")
        path = f"/projects/{projectId}"
        if projectObj is None:
            raise Exception("Requires a projectObj parameter")
        if 'name' not in projectObj.keys():
            raise KeyError("Requires name key in the project object")
        if 'description' not in projectObj.keys():
            raise KeyError("Requires description key in the project object")
        if 'rsid' not in projectObj.keys():
            raise KeyError("Requires rsid key in the project object")
        if 'owner' not in projectObj.keys():
            raise KeyError("Requires owner key in the project object")
        if type(projectObj['owner']) != dict:
            raise ValueError("Requires owner key to be a dictionary")
        if 'definition' not in projectObj.keys():
            raise KeyError("Requires definition key in the project object")
        if type(projectObj['definition']) != dict:
            raise ValueError("Requires definition key to be a dictionary")
        res = self.connector.putData(self.endpoint_company + path, data=projectObj, headers=self.header)
        return res

    def createProject(self, projectObj: dict = None) -> dict:
        """
        Create a project based on the definition you have set.
        Arguments:
            projectObj : REQUIRED : the dictionary to create a new Workspace.
                requires the following elements: name,description,rsid, definition, owner
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createProject")
        path = "/projects/"
        if projectObj is None:
            raise Exception("Requires a projectId parameter")
        if 'name' not in projectObj.keys():
            raise KeyError("Requires name key in the project object")
        if 'description' not in projectObj.keys():
            raise KeyError("Requires description key in the project object")
        if 'rsid' not in projectObj.keys():
            raise KeyError("Requires rsid key in the project object")
        if 'owner' not in projectObj.keys():
            raise KeyError("Requires owner key in the project object")
        if type(projectObj['owner']) != dict:
            raise ValueError("Requires owner key to be a dictionary")
        if 'definition' not in projectObj.keys():
            raise KeyError("Requires definition key in the project object")
        if type(projectObj['definition']) != dict:
            raise ValueError("Requires definition key to be a dictionary")
        res = self.connector.postData(self.endpoint_company + path, data=projectObj, headers=self.header)
        return res

    def getMarketingChannels(self, rsid: str|list[str] = None) -> list|dict:
        """
        Return the marketing channels for a given (list of) report suite ID.
        If list of reportSuite provided, returns a list. 
        If single reportSuite provided, returns a dict.
        Arguments:
            rsid : REQUIRED : The report suite ID or a list of reportSuite ID to retrieve the marketing channels for.
        """
        path = f"/marketingchannels"
        if self.loggingEnabled:
            self.logger.debug(f"starting getMarketingChannels for rsid: {rsid}")
        if rsid is None:
            raise ValueError("A report suite ID is required")
        elif type(rsid) == str:
            rsid = [rsid]
        elif type(rsid) != list:
            raise ValueError("rsid must be a string or a list of strings")
        data = {"rsidList": rsid}
        res = self.connector.postData(self.endpoint_company + path, json_data=data, headers=self.header)
        if len(res) == 1:
            return res[0]
        return res
    
    def getDataSourceAccounts(self,rsid:str=None)->list:
        """
        List all Data Sources accounts for a given report suite ID
        Arguments:
            rsid : REQUIRED : The report suite ID to retrieve the data source accounts for.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataSourceAccounts for rsid: {rsid}")
        if rsid is None:
            raise ValueError("A report suite ID is required")
        path = f"/datasources/account/{rsid}"
        res = self.connector.getData(self.endpoint_company + path, headers=self.header)
        return res
    
    def getDataSourceAccount(self, rsid:str=None, accountId: str = None) -> dict:
        """
        Retrieve a specific Data Source account by its ID.
        Arguments:
            rsid : REQUIRED : The report suite ID to which the data source account belongs.
            accountId : REQUIRED : The ID of the data source account to retrieve.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataSourceAccount for accountId: {accountId}")
        if accountId is None:
            raise ValueError("A data source account ID is required")
        path = f"/datasources/account/{rsid}/{accountId}"
        res = self.connector.getData(self.endpoint_company + path, headers=self.header)
        return res
    
    def createDataSourceAccount(self, rsid: str = None, dstype: str = None,name:str=None,email:str=None) -> dict:
        """
        Create a new Data Source account for a given report suite ID.
        Arguments:
            rsid : REQUIRED : The report suite ID to create the data source account for.
            dstype : REQUIRED : the type of data source account to create (e.g., "adobe", "custom").
            name : REQUIRED : The name of the data source account.
            email : REQUIRED : The email address associated with the data source account.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createDataSourceAccount for rsid: {rsid}")
        if rsid is None:
            raise ValueError("A report suite ID is required")
        params = {
            'type': dstype,
            'name': name,
            'email': email
        }
        path = f"/datasources/account/{rsid}"
        res = self.connector.postData(self.endpoint_company + path, params=params)
        return res
    
    def deleteDataSourceAccount(self, rsid: str = None, accountId: str = None) -> dict:
        """
        Delete a specific Data Source account by its ID.
        Arguments:
            rsid : REQUIRED : The report suite ID to which the data source account belongs.
            accountId : REQUIRED : The ID of the data source account to delete.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteDataSourceAccount for accountId: {accountId}")
        if rsid is None or accountId is None:
            raise ValueError("Both report suite ID and data source account ID are required")
        path = f"/datasources/account/{rsid}/{accountId}"
        res = self.connector.deleteData(self.endpoint_company + path, headers=self.header)
        return res
    
    def sendDataToDataSource(self, rsid: str = None, accountId: str = None, data: str = None) -> dict:
        """
        Send data to a specific Data Source account.
        Arguments:
            rsid : REQUIRED : The report suite ID to which the data source account belongs.
            accountId : REQUIRED : The ID of the data source account to send data to.
            data : REQUIRED : The path to the data to be sent. Expecting a .txt format.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting sendDataToDataSource for accountId: {accountId}")
        if rsid is None or accountId is None:
            raise ValueError("Both report suite ID and data source account ID are required")
        if data is None:
            raise ValueError("Data to be sent is required")
        path = f"/datasources/job/{rsid}/{accountId}"
        privateHeader = deepcopy(self.header)
        # requests must set "multipart/form-data; boundary=..." itself; any other Content-Type breaks the upload (HTTP 415).
        # None (not pop) is needed, because the session also carries the default "application/json" header
        # and requests only drops a session header if the request sets it to None.
        privateHeader['Content-Type'] = None
        with open(data, 'rb') as f:
            files = {'file': (os.path.basename(data), f, 'text/plain')}
            res = self.connector.postData(self.endpoint_company + path, files=files, headers=privateHeader)
        return res
    
    def getDataSourceJobs(self, rsid: str = None, accountId: str = None, status:str=None, start_date:str=None,end_date:str=None,format: str = "df") -> JsonListOrDataFrameType:
        """
        Retrieve all jobs associated with a Data Sources account. Jobs are automatically created with each file upload.
        Arguments:
            rsid : REQUIRED : The report suite ID to which the data source account belongs.
            accountId : REQUIRED : The ID of the data source account to retrieve jobs for.
            status : OPTIONAL : Possible to filter for certain status: "uploaded", "processing", "success", "failure", and "deleted"
            start_date : OPTIONAL : The start date to filter jobs from (format: 'YYYY-MM-DD hh:mm:ss').
            end_date : OPTIONAL : The end date to filter jobs to (format: 'YYYY-MM-DD hh:mm:ss').
            format : OPTIONAL : format of the output. 2 values "df" for dataframe (default) and "raw" for raw json.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataSourceJobs for accountId: {accountId}")
        if rsid is None or accountId is None:
            raise ValueError("Both report suite ID and data source account ID are required")
        path = f"/datasources/job/{rsid}/{accountId}"
        params = {'page':1}
        if status is not None:
            params['status'] = status
        if start_date is not None:
            params['startDate'] = start_date
        if end_date is not None:
            params['endDate'] = end_date
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        data = res.get('jobs', [])
        lastPage = res.get('totalPages', 1)
        curr_page = res.get('page', 1)
        while curr_page < lastPage:
            curr_page += 1
            params['page'] = curr_page
            res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
            data += res.get('jobs', [])
            lastPage = res.get('totalPages', 1)
            curr_page = res.get('page', 1)
        if format == "df":
            df = pd.DataFrame(data)
            if df.empty != False:
                df['started_processing_date'] = pd.to_datetime(df['started_processing_date'], format='%Y-%m-%d %H:%M:%S')
                df['finished_processing_date'] = pd.to_datetime(df['finished_processing_date'], format='%Y-%m-%d %H:%M:%S')
            return df
        return data
    
    def getDataSourceJob(self, rsid: str = None, accountId: str = None, jobId: str = None) -> dict:
        """
        Retrieve a specific Data Source job by its ID.
        Arguments:
            rsid : REQUIRED : The report suite ID to which the data source account belongs.
            accountId : REQUIRED : The ID of the data source account to which the job belongs.
            jobId : REQUIRED : The ID of the data source job to retrieve.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataSourceJob for jobId: {jobId}")
        if rsid is None or accountId is None or jobId is None:
            raise ValueError("Report suite ID, data source account ID, and job ID are all required")
        path = f"/datasources/job/{rsid}/{accountId}/{jobId}"
        res = self.connector.getData(self.endpoint_company + path, headers=self.header)
        return res
    


    def findComponentsUsage(self, components: list = None,
                            projectDetails: list = None,
                            segments: Union[list, pd.DataFrame] = None,
                            calculatedMetrics: Union[list, pd.DataFrame] = None,
                            recursive: bool = False,
                            regexUsed: bool = False,
                            verbose: bool = False,
                            resetProjectDetails: bool = False,
                            rsidSuffix: bool = False,
                            ) -> dict:
        """
        Find the usage of components in the different part of Adobe Analytics setup.
        Projects, Segment, Calculated metrics.
        Arguments:
            components : REQUIRED : list of component to look for.
                        Example : evar10,event1,prop3,segmentId, calculatedMetricsId
            projectDetails: OPTIONAL : list of instances of Project class.
            segments : OPTIONAL : If you wish to pass the segments to look for. (should contain definition)
            calculatedMetrics : OPTIONAL : If you wish to pass the segments to look for. (should contain definition)
            recursive : OPTIONAL : if set to True, will also find the reference where the meta component are used.
                segments based on your elements will also be searched to see where they are located.
            regexUsed : OPTIONAL : If set to True, the element are definied as a regex and some default setup is turned off.
            resetProjectDetails : OPTIONAL : Set to false by default. If set to True, it will NOT use the cache.
            rsidSuffix : OPTIONAL : If you do not give projectDetails and you want to look for rsid usage in report for dimensions and metrics.
        """
        if components is None or type(components) != list:
            raise ValueError("components must be present as a list")
        if self.loggingEnabled:
            self.logger.debug(f"starting findComponentsUsage for {components}")
        listComponentProp = [comp for comp in components if 'prop' in comp]
        listComponentVar = [comp for comp in components if 'evar' in comp]
        listComponentEvent = [comp for comp in components if 'event' in comp]
        listComponentSegs = [comp for comp in components if comp.startswith('s')]
        listComponentCalcs = [comp for comp in components if comp.startswith('cm')]
        restComponents = set(components) - set(
            listComponentProp + listComponentVar + listComponentEvent + listComponentSegs + listComponentCalcs)
        listDefaultElements = [comp for comp in restComponents]
        listRecusion = []
        ## adding unregular ones
        regPartSeg = r"('|\.)"  ## ensure to not catch evar100 for evar10
        regPartProj = r"($|\.|\::)"  ## ensure to not catch evar100 for evar10
        if regexUsed:
            if self.loggingEnabled:
                self.logger.debug(f"regex is used")
            regPartSeg = ""
            regPartProj = ""
        ## Segments
        if verbose:
            print('retrieving segments')
        if self.loggingEnabled:
            self.logger.debug(f"retrieving segments")
        if len(self.segments) == 0 and segments is None:
            self.segments = self.getSegments(extended_info=True)
            mySegments = self.segments
        elif len(self.segments) > 0 and segments is None:
            mySegments = self.segments
        elif segments is not None:
            if type(segments) == list:
                mySegments = pd.DataFrame(segments)
            elif type(segments) == pd.DataFrame:
                mySegments = segments
        else:
            mySegments = segments
        ### Calculated Metrics
        if verbose:
            print('retrieving calculated metrics')
        if self.loggingEnabled:
            self.logger.debug(f"retrieving calculated metrics")
        if len(self.calculatedMetrics) == 0 and calculatedMetrics is None:
            self.calculatedMetrics = self.getCalculatedMetrics(extended_info=True)
            myMetrics = self.calculatedMetrics
        elif len(self.segments) > 0 and calculatedMetrics is None:
            myMetrics = self.calculatedMetrics
        elif calculatedMetrics is not None:
            if type(calculatedMetrics) == list:
                myMetrics = pd.DataFrame(calculatedMetrics)
            elif type(calculatedMetrics) == pd.DataFrame:
                myMetrics = calculatedMetrics
        else:
            myMetrics = calculatedMetrics
        ### Projects
        if (len(self.projectsDetails) == 0 and projectDetails is None) or resetProjectDetails:
            if self.loggingEnabled:
                self.logger.debug(f"retrieving projects details")
            self.projectDetails = self.getAllProjectDetails(verbose=verbose, rsidSuffix=rsidSuffix)
            myProjectDetails = (self.projectsDetails[key].to_dict() for key in self.projectsDetails)
        elif len(self.projectsDetails) > 0 and projectDetails is None and resetProjectDetails == False:
            if self.loggingEnabled:
                self.logger.debug(f"transforming projects details")
            myProjectDetails = (self.projectsDetails[key].to_dict() for key in self.projectsDetails)
        elif projectDetails is not None:
            if self.loggingEnabled:
                self.logger.debug(f"setting the project details")
            if isinstance(projectDetails[0], Project):
                myProjectDetails = (item.to_dict() for item in projectDetails)
            elif isinstance(projectDetails[0], dict):
                myProjectDetails = (Project(item).to_dict() for item in projectDetails)
        else:
            raise Exception("Project details were not able to be processed")
        teeProjects: tuple = tee(
            myProjectDetails)  ## duplicating the project generator for recursive pass (low memory - intensive computation)
        returnObj = {element: {'segments': [], 'calculatedMetrics': [], 'projects': []} for element in components}
        recurseObj = defaultdict(list)
        if verbose:
            print('search started')
            print(f'recursive option : {recursive}')
            print('start looking into segments')
        if self.loggingEnabled:
            self.logger.debug(f"Analyzing segments")
        for _, seg in mySegments.iterrows():
            for prop in listComponentProp:
                if re.search(f"{prop + regPartSeg}", str(seg['definition'])):
                    returnObj[prop]['segments'].append({seg['name']: seg['id']})
                    if recursive:
                        listRecusion.append(seg['id'])
            for var in listComponentVar:
                if re.search(f"{var + regPartSeg}", str(seg['definition'])):
                    returnObj[var]['segments'].append({seg['name']: seg['id']})
                    if recursive:
                        listRecusion.append(seg['id'])
            for event in listComponentEvent:
                if re.search(f"{event}'", str(seg['definition'])):
                    returnObj[event]['segments'].append({seg['name']: seg['id']})
                    if recursive:
                        listRecusion.append(seg['id'])
            for element in listDefaultElements:
                if re.search(f"{element}", str(seg['definition'])):
                    returnObj[element]['segments'].append({seg['name']: seg['id']})
                    if recursive:
                        listRecusion.append(seg['id'])
        if self.loggingEnabled:
            self.logger.debug(f"Analyzing calculated metrics")
        if verbose:
            print('start looking into calculated metrics')
        for _, met in myMetrics.iterrows():
            for prop in listComponentProp:
                if re.search(f"{prop + regPartSeg}", str(met['definition'])):
                    returnObj[prop]['calculatedMetrics'].append({met['name']: met['id']})
                    if recursive:
                        listRecusion.append(met['id'])
            for var in listComponentVar:
                if re.search(f"{var + regPartSeg}", str(met['definition'])):
                    returnObj[var]['calculatedMetrics'].append({met['name']: met['id']})
                    if recursive:
                        listRecusion.append(met['id'])
            for event in listComponentEvent:
                if re.search(f"{event}'", str(met['definition'])):
                    returnObj[event]['calculatedMetrics'].append({met['name']: met['id']})
                    if recursive:
                        listRecusion.append(met['id'])
            for element in listDefaultElements:
                if re.search(f"{element}'", str(met['definition'])):
                    returnObj[element]['calculatedMetrics'].append({met['name']: met['id']})
                    if recursive:
                        listRecusion.append(met['id'])
        if verbose:
            print('start looking into projects')
        if self.loggingEnabled:
            self.logger.debug(f"Analyzing projects")
        for proj in teeProjects[0]:
            ## mobile reports don't have dimensions.
            if proj['reportType'] == "desktop":
                for prop in listComponentProp:
                    for element in proj['dimensions']:
                        if re.search(f"{prop + regPartProj}", element):
                            returnObj[prop]['projects'].append({proj['name']: proj['id']})
                for var in listComponentVar:
                    for element in proj['dimensions']:
                        if re.search(f"{var + regPartProj}", element):
                            returnObj[var]['projects'].append({proj['name']: proj['id']})
                for event in listComponentEvent:
                    for element in proj['metrics']:
                        if re.search(f"{event}", element):
                            returnObj[event]['projects'].append({proj['name']: proj['id']})
                for seg in listComponentSegs:
                    for element in proj.get('segments', []):
                        if re.search(f"{seg}", element):
                            returnObj[seg]['projects'].append({proj['name']: proj['id']})
                for met in listComponentCalcs:
                    for element in proj.get('calculatedMetrics', []):
                        if re.search(f"{met}", element):
                            returnObj[met]['projects'].append({proj['name']: proj['id']})
                for element in listDefaultElements:
                    for met in proj['calculatedMetrics']:
                        if re.search(f"{element}", met):
                            returnObj[element]['projects'].append({proj['name']: proj['id']})
                    for dim in proj['dimensions']:
                        if re.search(f"{element}", dim):
                            returnObj[element]['projects'].append({proj['name']: proj['id']})
                    for rsid in proj['rsids']:
                        if re.search(f"{element}", rsid):
                            returnObj[element]['projects'].append({proj['name']: proj['id']})
                    for event in proj['metrics']:
                        if re.search(f"{element}", event):
                            returnObj[element]['projects'].append({proj['name']: proj['id']})
        if recursive:
            if verbose:
                print('start looking into recursive elements')
            if self.loggingEnabled:
                self.logger.debug(f"recursive option checked")
            for proj in teeProjects[1]:
                for rec in listRecusion:
                    for element in proj.get('segments', []):
                        if re.search(f"{rec}", element):
                            recurseObj[rec].append({proj['name']: proj['id']})
                    for element in proj.get('calculatedMetrics', []):
                        if re.search(f"{rec}", element):
                            recurseObj[rec].append({proj['name']: proj['id']})
        if recursive:
            returnObj['recursion'] = recurseObj
        if verbose:
            print('done')
        return returnObj

    def getUsageLogs(self,
                     startDate: str = None,
                     endDate: str = None,
                     eventType: str = None,
                     event: str = None,
                     rsid: str = None,
                     login: str = None,
                     ip: str = None,
                     limit: int = 100,
                     max_result: int = None,
                     format: str = "df",
                     verbose: bool = False,
                     **kwargs) -> dict:
        """
        Returns the Audit Usage Logs from your company analytics setup.
        Arguments:
            startDate : REQUIRED : Start date, format : 2020-12-01T00:00:00-07.(default 60 days prior today)
            endDate : REQUIRED : End date, format : 2020-12-15T14:32:33-07. (default today)
                Should be a maximum of a 3 month period between startDate and endDate.
            eventType : OPTIONAL : The numeric id for the event type you want to filter logs by.
                Please reference the lookup table in the LOGS_EVENT_TYPE
            event : OPTIONAL : The event description you want to filter logs by.
                No wildcards are permitted, but this filter is case insensitive and supports partial matches.
            rsid : OPTIONAL : ReportSuite ID to filter on.
            login : OPTIONAL : The login value of the user you want to filter logs by. This filter functions as an exact match.
            ip : OPTIONAL : The IP address you want to filter logs by. This filter supports a partial match.
            limit : OPTIONAL : Number of results per page.
            max_result : OPTIONAL : Number of maximum amount of results if you want. If you want to cap the process. Ex : max_result=1000
            format : OPTIONAL : If you wish to have a DataFrame ("df" - default) or list("raw") as output.
            verbose : OPTIONAL : Set it to True if you want to have console info.
        possible kwargs:
            page : page number (default 0)
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getUsageLogs")
        import datetime
        now = datetime.datetime.now()
        if startDate is None:
            startDate = datetime.datetime.isoformat(now - datetime.timedelta(days=60)).split('.')[0]
        if endDate is None:
            endDate = datetime.datetime.isoformat(now).split('.')[0]
        path = "/auditlogs/usage"
        params = {"page": kwargs.get('page', 0), "limit": limit, "startDate": startDate, "endDate": endDate}
        if eventType is not None:
            params['eventType'] = eventType
        if event is not None:
            params['event'] = event
        if rsid is not None:
            params['rsid'] = rsid
        if login is not None:
            params['login'] = login
        if ip is not None:
            params['ip'] = ip
        if self.loggingEnabled:
            self.logger.debug(f"params: {params}")
        res = self.connector.getData(self.endpoint_company + path, params=params, verbose=verbose)
        data = res['content']
        lastPage = res['lastPage']
        while lastPage == False:
            params["page"] += 1
            res = self.connector.getData(self.endpoint_company + path, params=params, verbose=verbose)
            data += res['content']
            lastPage = res['lastPage']
            if max_result is not None:
                if len(data) >= max_result:
                    lastPage = True
        if format == "df":
            df = pd.DataFrame(data)
            return df
        return data

    def getTopItems(self, rsid: str = None, dimension: str = None, dateRange: str = None, searchClause: str = None,
                    lookupNoneValues: bool = True, limit: int = 10, verbose: bool = False, **kwargs) -> object:
        """
        Returns the top items of a request.
        Arguments:
            rsid : REQUIRED : ReportSuite ID of the data
            dimension : REQUIRED : The dimension to retrieve
            dateRange : OPTIONAL : Format YYYY-MM-DD/YYYY-MM-DD (default 90 days)
            searchClause : OPTIONAL : General search string; wrap with single quotes. Example: 'PageABC'
            lookupNoneValues : OPTIONAL : None values to be included (default True)
            limit : OPTIONAL : Number of items to be returned per page.
            verbose : OPTIONAL : If you want to have comments displayed (default False)
        possible kwargs:
            page : page to look for
            startDate : start date with format YYYY-MM-DD
            endDate : end date with format YYYY-MM-DD
            searchAnd, searchOr, searchNot, searchPhrase : Search element to be included (or not), partial match or not.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getTopItems")
        path = "/reports/topItems"
        page = kwargs.get("page", 0)
        if rsid is None:
            raise ValueError("Require a reportSuite ID")
        if dimension is None:
            raise ValueError("Require a dimension")
        params = {"rsid": rsid, "dimension": dimension, "lookupNoneValues": lookupNoneValues, "limit": limit,
                  "page": page}
        if searchClause is not None:
            params["search-clause"] = searchClause
        if dateRange is not None and '/' in dateRange:
            params["dateRange"] = dateRange
        if kwargs.get('page', None) is not None:
            params["page"] = kwargs.get('page')
        if kwargs.get("startDate", None) is not None:
            params["startDate"] = kwargs.get("startDate")
        if kwargs.get("endDate", None) is not None:
            params["endDate"] = kwargs.get("endDate")
        if kwargs.get("searchAnd", None) is not None:
            params["searchAnd"] = kwargs.get("searchAnd")
        if kwargs.get("searchOr", None) is not None:
            params["searchOr"] = kwargs.get("searchOr")
        if kwargs.get("searchNot", None) is not None:
            params["searchNot"] = kwargs.get("searchNot")
        if kwargs.get("searchPhrase", None) is not None:
            params["searchPhrase"] = kwargs.get("searchPhrase")
        last_page = False
        if verbose:
            print('Starting to fetch the data...')
        data = []
        while not last_page:
            if verbose:
                print(f'request page : {page}')
            res = self.connector.getData(self.endpoint_company + path, params=params)
            last_page = res.get("lastPage", True)
            data += res["rows"]
            page += 1
            params["page"] = page
        df = pd.DataFrame(data)
        return df

    def getAnnotations(self, full: bool = True, includeType: str = 'all', limit: int = 1000, page: int = 0) -> list:
        """
        Returns a list of the available annotations
        Arguments:
            full : OPTIONAL : If set to True (default), returned all available information of the annotation.
            includeType : OPTIONAL : use to return only "shared" or "all"(default) annotation available.
            limit : OPTIONAL : number of result per page (default 1000)
            page : OPTIONAL : page used for pagination
        """
        params = {"includeType": includeType, "page": page}
        if full:
            params[
                'expansion'] = "name,description,dateRange,color,applyToAllReports,scope,createdDate,modifiedDate,modifiedById,tags,shares,sharesFullName,approved,favorite,owner,usageSummary,companyId,reportSuiteName,rsid,usageSummary,ownerFullName,usageSummaryWithRelevancyScore"
        path = f"/annotations"
        lastPage = False
        data = []
        while lastPage == False:
            res = self.connector.getData(self.endpoint_company + path, params=params)
            data += res.get('content', [])
            lastPage = res.get('lastPage', True)
            params['page'] += 1
        return data

    def getAnnotation(self, annotationId: str = None) -> dict:
        """
        Return a specific annotation definition.
        Arguments:
            annotationId : REQUIRED : The annotation ID
        """
        if annotationId is None:
            raise ValueError("Require an annotation ID")
        path = f"/annotations/{annotationId}"
        params = {
            "expansion": "name,description,dateRange,color,applyToAllReports,scope,createdDate,modifiedDate,modifiedById,tags,shares,approved,favorite,owner,usageSummary,companyId,reportSuiteName,rsid"
        }
        res = self.connector.getData(self.endpoint_company + path, params=params)
        return res

    def deleteAnnotation(self, annotationId: str = None) -> dict:
        """
        Delete a specific annotation definition.
        Arguments:
            annotationId : REQUIRED : The annotation ID to be deleted
        """
        if annotationId is None:
            raise ValueError("Require an annotation ID")
        path = f"/annotations/{annotationId}"
        res = self.connector.deleteData(self.endpoint_company + path)
        return res

    def createAnnotation(self,
                         name: str = None,
                         dateRange: str = None,
                         rsid: str = None,
                         metricIds: list = None,
                         dimensionObj: list = None,
                         description: str = None,
                         filterIds: list = None,
                         applyToAllReports: bool = False,
                         data:dict=None,
                         **kwargs
                         ) -> dict:

        """
        Create an Annotation.
        Arguments:
            name : REQUIRED : Name of the annotation
            dateRange : REQUIRED : Date range of the annotation to be used.
                Example: 2022-04-19T00:00:00/2022-04-19T23:59:59
            rsid : REQUIRED : ReportSuite ID
            metricIds : OPTIONAL : List of metrics ID to be annotated
            filterIds : OPTIONAL : List of Segments ID to apply for annotation for context.
            dimensionObj : OPTIONAL : List of dimensions object specification:
                {
                    componentType: "dimension"
                    dimensionType: "string"
                    id: "variables/product"
                    operator: "streq"
                    terms: ["unknown"]
                }
            applyToAllReports : OPTIONAL : If the annotation apply to all ReportSuites.
            data : OPTIONAL : If you want to pass a dictionary representing annotation definition to be used for the annotation.
        possible kwargs:
            colors: Color to be used, examples: "STANDARD1"
            shares: List of userId for sharing the annotation
            tags: List of tagIds to be applied
            favorite: boolean to set the annotation as favorite (false by default)
            approved: boolean to set the annotation as approved (false by default)
            
        """
        path = f"/annotations"
        description = description or "api generated"
        data = {
            "name": name,
            "description": description,
            "dateRange": dateRange,
            "color": kwargs.get('colors', "STANDARD1"),
            "applyToAllReports": applyToAllReports,
            "scope": {
                "metrics": [],
                "filters": []
            },
            "tags": [],
            "approved": kwargs.get('approved', False),
            "favorite": kwargs.get('favorite', False),
            "rsid": rsid
        }
        if metricIds is not None and type(metricIds) == list:
            for metric in metricIds:
                data['scopes']['metrics'].append({
                    "id": metric,
                    "componentType": "metric"
                })
        if filterIds is None and type(filterIds) == list:
            for filter in filterIds:
                data['scopes']['filters'].append({
                    "id": filter,
                    "componentType": "segment"
                })
        if dimensionObj is not None and type(dimensionObj) == list:
            for obj in dimensionObj:
                data['scopes']['filters'].append(obj)
        if kwargs.get("shares", None) is not None:
            data['shares'] = []
            for user in kwargs.get("shares", []):
                data['shares'].append({
                    "shareToId": user,
                    "shareToType": "user"
                })
        if kwargs.get('tags', None) is not None:
            for tag in kwargs.get('tags'):
                res = self.getTag(tag)
                data['tags'].append({
                    "id": tag,
                    "name": res['name']
                })
        res = self.connector.postData(self.endpoint_company + path, data=data)
        return res

    def updateAnnotation(self, annotationId: str = None, annotationObj: dict = None) -> dict:
        """
        Update an annotation based on its ID. PUT method.
        Arguments:
            annotationId : REQUIRED : The annotation ID to be updated
            annotationObj : REQUIRED : The object to replace the annotation.
        """
        if annotationObj is None or type(annotationObj) != dict:
            raise ValueError('Require a dictionary representing the annotation definition')
        if annotationId is None:
            raise ValueError('Require the annotation ID')
        path = f"/annotations/{annotationId}"
        res = self.connector.putData(self.endpoint_company + path, data=annotationObj)
        return res

    def getDataWarehouseReports(self,
                                scheduledRequestUUID: str = None,
                                status: str = None,
                                createdAfter: str = None,
                                createdBefore: str = None,
                                updatedAfter: str = None,
                                limit: int = 1000) -> dict:
        """
        Get all DW reports that matched filter parameters.
        Arguments:
            scheduledRequestUUID : OPTIONAL : THe schedule report UUID generated by this report
            status : OPTIONAL : Status of the report Generation, can be any of ["Completed", "Canceled", "Processing", "Pending", "Created", "Error - Failure To Send", "Error - Processing"]
            createdAfter : OPTIONAL : Filters for reports created on or after the specified datetime
            createdBefore : OPTIONAL : Filters for reports created on or before the specified datetime
            updatedAfter : OPTIONAL : Filters for reports updated on or after the specified datetime
            limit : OPTIONAL : Maximum amount of data returned
        """
        if scheduledRequestUUID is None:
            raise ValueError("Required a scheduled request UUID")
        path = '/data_warehouse/report'
        params = {"limit": limit}
        params['scheduledRequestUUID'] = scheduledRequestUUID
        if status is not None and status in ["Completed", "Canceled", "Processing", "Pending", "Created",
                                             "Error - Failure To Send", "Error - Processing"]:
            params["status"] = status
        if createdAfter is not None:
            params["createdAfter"] = createdAfter
        if createdBefore is not None:
            params['createdBefore'] = createdBefore
        if updatedAfter is not None:
            params["updatedAfter"] = updatedAfter
        res = self.connector.getData(self.endpoint_company + path, params=params)
        return res

    def getDataWarehouseReport(self, reportUUID: str = None) -> dict:
        """
        Return a single report information out of the report UUID.
        Arguments:
            reportUUID : REQUIRED : the report UUID
        """
        if reportUUID is None:
            raise ValueError("Require a report UUID")
        path = f'/data_warehouse/report/{reportUUID}'
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def resendDataWarehouseReport(self, reportUUID: str = None, ) -> dict:
        """
        Resend the data warehouse already completed.
        Argument:
            reportUUID : REQUIRED : the report UUID
        """
        if reportUUID is None:
            raise ValueError("Require a report UUID")
        path = f'/data_warehouse/report/{reportUUID}'
        data = {
            "metadata": {
                "status": "resend"
            }
        }
        res = self.connector.putData(self.endpoint_company + path, data=data)
        return res

    def getDataWarehouseScheduledRequests(self,
                                          rsid: str = None,
                                          limit: int = 1000,
                                          createdAfter: str = None,
                                          createdBefore: str = None,
                                          updatedAfter: str = None, 
                                          status:str=None) -> dict:
        """
        Get all DW scheduled requests that matched filter parameters.
        Arguments:
            rsid : REQUIRED : The reportSuite ID
            limit : OPTIONAL : Maximum amount of data returned (default 1000)
            createdAfter : OPTIONAL : Filters for reports created on or after the specified datetime
            createdBefore : OPTIONAL : Filters for reports created on or before the specified datetime
            updatedAfter : OPTIONAL : Filters for reports updated on or after the specified datetime
            status : OPTIONAL : Status of the report Generation, can be any of ["Scheduled", "Completed", "Canceled", "Error"]
        """
        if rsid is None:
            raise ValueError("Required a reportSuite ID")
        path = '/data_warehouse/scheduled'
        params = {"limit": limit, "rsid": rsid}
        if createdAfter is not None:
            params["createdAfter"] = createdAfter
        if createdBefore is not None:
            params['createdBefore'] = createdBefore
        if updatedAfter is not None:
            params["updatedAfter"] = updatedAfter
        if status is not None and status in ["Scheduled", "Completed", "Canceled", "Error"]:
            params["status"] = status
        res = self.connector.getData(self.endpoint_company + path, params=params)
        return res

    def getDataWarehouseScheduledRequest(self, scheduleUUID: str = None) -> dict:
        """
        Return a single request information out of the schedule UUID.
        Arguments:
            scheduleUUID : REQUIRED : the scheduled Request UUID
        """
        if scheduleUUID is None:
            raise ValueError("Require a report UUID")
        path = f'/data_warehouse/scheduled/{scheduleUUID}'
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def createDataWarehouseScheduledRequest(self,
                    requestDict:dict=None,
                    frequency:str="runOnceSetPeriod",
                    periodSettings:dict=None,
                    scheduleAt:str=None,
                    reportName:str=None,
                    preset:str=None,
                    startDateTime:str=None,
                    endDateTime:str=None,
                    dimensionsList:list=None,
                    metricList:list=None,
                    rsid:str=None,
                    segmentList:list=None,
                    exportLocationUUID:str=None,
                    cancelSettings:dict=None
                    )->dict:
        """
        Create a Data Warehouse request based on either the dictionary provided or the parameters filled.
        Arguments:
            requestDict : OPTIONAL : The complete dictionary definition for a datawarehouse export.
                If not provided, require the other parameters to be used.
            reportName : OPTIONAL : The name of the report
            frequency : OPTIONAL : By default send once (possible value : daily,monthly,hourly)
            periodSettings : OPTIONAL : The full Period Setting object to override.
                    Example: 
                    {
                        "frequency": "string",
                        "every": 0,
                        "dayOfMonth": 0,
                        "dayOfWeek": "string",
                        "month": "string",
                        "weekOfMonth": "string"
                    }
            scheduleAt : OPTIONAL : If you want to send the request at a specific time (2023-01-01T00:00:00)
            preset : OPTIONAL : If a preset time range is defined (otherwise startDate or )
            startDateTime : OPTIONAL : The date time to use for start "2023-01-01T00:00:00Z"
            endDateTime : OPTIONAL : The date time  to use for end "2023-01-01T00:00:00Z"
            dimensionsList : OPTIONAL : List of dimensions to use, example : [{"id":"variables/prop1"}]
            metricList : OPTIONAL : List of metrics to use, example : ["id": "metrics/visitors"]
            rsid : OPTIONAL : Which reportSuite to use.
            segmentList : OPTIONAL : List of segments to use, example : ['seg1','seg2']
            dateGranularity : OPTIONAL : if you wish to have granularity. value (dayly,monthly,)
            exportLocationUUID : OPTIONAL : The export Location to be used.
            cancelSettings : OPTIONAL : cancel method for scheduled that run more than once.
                            Example:
                            {
                                "cancelMethod": "afterOccurrences",
                                "endAfterNumOccurrences": 10
                            }
        Example of requestDict:
        {
            "schedule": {
                "periodSettings": {
                    "frequency": "daily"
                }, "cancelSettings": {
                    "cancelMethod": "afterOccurrences",
                    "endAfterNumOccurrences": 10
                }
            },
            "request": {
                "name": "Run Daily Example",
                "reportParameters": {
                    "reportRange": {
                        "preset": "Yesterday"
                    },
                    "dimensionList": [
                        {"id":"variables/evar1"}
                    ],
                    "metricList": [
                        {
                            "id": "metrics/visitors"
                        }
                    ]
                },
                "rsid": "examplersid"
            },
            "delivery": {
                "exportLocationUUID": "000fxf00-12d1-1234-a6aa-00000000000a"
                }
            }
            }
        """
        path = f'/data_warehouse/scheduled/'
        if requestDict is not None and type(requestDict) == dict:
            res = self.connector.postData(self.endpoint_company+path,data=requestDict)
        else:
            if metricList is None or dimensionsList is None or rsid is None:
                raise Exception("You need to define dimensions and metrics and rsid")
            data = {
                "schedule": {
                    "periodSettings": {
                        "frequency": frequency
                    }
                },
                "request": {
                    "name": reportName,
                    "reportParameters": {
                        "reportRange": {
                            "preset": "Yesterday"
                        },
                        "dimensionList": dimensionsList,
                        "metricList": metricList
                    },
                    "rsid": rsid
                },
                "delivery": {
                    "exportLocationUUID": exportLocationUUID
                    }
                }
            if periodSettings is not None and type(periodSettings) == dict:
                data["schedule"]["periodSettings"] = periodSettings
            if cancelSettings is not None and type(cancelSettings) == dict:
                data["schedule"]["cancelSettings"] = cancelSettings
            if preset is not None and (startDateTime is None and endDateTime is None):
                data['request']["reportRange"]['preset'] = preset
            if startDateTime is not None and endDateTime is not None:
                data['request']["reportRange"] = {
                    "startDateTime": startDateTime,
                    "endDateTime":endDateTime
                }
            if segmentList is not None and type(segmentList)==list:
                if type(segmentList[0]) == str:
                    segmentList = [{'namespace':'Segment Service','id':seg} for seg in segmentList]
                data['request']["segmentList"] = segmentList
            if scheduleAt is not None:
                data['schedule']["scheduleAt"] = scheduleAt
            res = self.connector.postData(self.endpoint_company+path,data=data)
        return res


    def getDataWarehouseDeliveryAccounts(self) -> dict:
        """
        Get All delivery Account used by a company.
        """
        path = f'/data_warehouse/delivery/account'
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def getDataWarehouseDeliveryProfile(self) -> dict:
        """
        Get all Delivery Profile for a given global company id
        """
        path = f'/data_warehouse/delivery/profile'
        res = self.connector.getData('https://analytics.adobe.io' + path)
        return res

    def compareReportSuites(self, listRsids: list = None, element: str = 'dimensions', comparison: str = "full",
                            save: bool = False) -> pd.DataFrame:
        """
        Compare reportSuite on dimensions (default) or metrics based on the comparison selected.
        Returns a dataframe with multi-index and a column telling which elements are differents
        Arguments:
            listRsids : REQUIRED : list of report suite ID to compare
            element : REQUIRED : Elements to compare. 2 possible choices:
                dimensions (default)
                metrics
            comparison : REQUIRED : Type of comparison to do:
                full (default) : compare name and settings
                name : compare only names
            save : OPTIONAL : if you want to save in a csv.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting compareReportSuites")
        if listRsids is None or type(listRsids) != list:
            raise ValueError("Require a list of rsids")
        if element == "dimensions":
            if self.loggingEnabled:
                self.logger.debug(f"dimensions selected")
            listDFs = [self.getDimensions(rsid, full=True) for rsid in listRsids]
        elif element == "metrics":
            listDFs = [self.getMetrics(rsid, full=True) for rsid in listRsids]
            if self.loggingEnabled:
                self.logger.debug(f"metrics selected")
        for df, rsid in zip(listDFs, listRsids):
            df['rsid'] = rsid
            df.set_index('id', inplace=True)
            df.set_index('rsid', append=True, inplace=True)
        df = pd.concat(listDFs)
        df = df.unstack()
        if comparison == 'name':
            df_name = df['name'].copy()
            ## transforming to a new df with boolean value comparison to col 0
            temp_df = df_name.eq(df_name.iloc[:, 0], axis=0)
            ## now doing a complete comparison of all boolean with all
            df_name['different'] = ~temp_df.eq(temp_df.iloc[:, 0], axis=0).all(1)
            if save:
                df_name.to_csv(f'comparison_name_{int(time.time())}.csv')
                if self.loggingEnabled:
                    self.logger.debug(f'Name only comparison, file : comparison_name_{int(time.time())}.csv')
            return df_name
        ## retrieve main indexes from multi level indexes
        mainIndex = set([val[0] for val in list(df.columns)])
        dict_temp = {}
        for index in mainIndex:
            temp_df = df[index].copy()
            temp_df.fillna('', inplace=True)
            ## transforming to a new df with boolean value comparison to col 0
            temp_df.eq(temp_df.iloc[:, 0], axis=0)
            ## now doing a complete comparison of all boolean with all
            dict_temp[index] = list(temp_df.eq(temp_df.iloc[:, 0], axis=0).all(1))
        df_bool = pd.DataFrame(dict_temp)
        df['different'] = list(~df_bool.eq(df_bool.iloc[:, 0], axis=0).all(1))
        if save:
            df.to_csv(f'comparison_full_{element}_{int(time.time())}.csv')
            if self.loggingEnabled:
                self.logger.debug(f'Full comparison, file : comparison_full_{element}_{int(time.time())}.csv')
        return df

    def shareComponent(self, componentId: str = None, componentType: str = None, shareToId: int = None,
                       shareToImsId: int = None, shareToType: str = None, shareToLogin: str = None,
                       accessLevel: str = None, shareFromImsId: str = None) -> dict:
        """
        Shares a component with an individual or a group (product profile ID) a dictionary on the calculated metrics requested.
        Returns the JSON response from the API.
        Arguments:
            componentId : REQUIRED : The component ID to share.
            componentType : REQUIRED : The component Type ("calculatedMetric", "segment", "project", "dateRange")
            shareToId: ID of the user or the group to share to
            shareToImsId: IMS ID of the user to share to (alternative to ID)
            shareToLogin: Login of the user to share to (alternative to ID)
            shareToType: "group" => share to a group (product profile), "user" => share to a user, "all" => share to all users (in this case, no shareToId or shareToImsId is needed)
        """

        if self.loggingEnabled:
            self.logger.debug(f"Starting to share component ID {componentId} with parameters: {locals()}")
        path = f"/componentmetadata/shares/"
        data = {
            "accessLevel": accessLevel,
            "componentId": componentId,
            "componentType": componentType,
            "shareToId": shareToId,
            "shareToImsId": shareToImsId,
            "shareToLogin": shareToLogin,
            "shareToType": shareToType
        }
        res = self.connector.postData(self.endpoint_company + path, data=data)
        return res

    def getShares(self)->list:
        """
        Returns a list of all shares available for the company.
        """
        params = {"limit": 100}
        path = f"/componentmetadata/shares"
        res = self.connector.getData(self.endpoint_company + path, params=params)
        lastPage = res.get('lastPage', True)
        data = res.get('content', [])
        if lastPage == False:
            params["page"] = 1
            while lastPage == False:
                res = self.connector.getData(self.endpoint_company + path, params=params)
                data += res.get('content', [])
                lastPage = res.get('lastPage', True)
                params['page'] += 1
        return data
    
    def getShare(self,shareId:str=None)->dict:
        """
        Returns a specific share information.
        Arguments:
            shareId : REQUIRED : The share ID to be retrieved
        """
        if shareId is None:
            raise ValueError("Require a share ID")
        path = f"/componentmetadata/shares/{shareId}"
        res = self.connector.getData(self.endpoint_company + path)
        return res
    
    def getShareComponents(self,componentType:str=None,componentIds:list=None)->list:
        """
        Returns a list of components shared.
        Arguments:
            componentType : REQUIRED : The component type to be retrieved (dashboard, bookmark, calculatedMetric, project, dateRange, metric, dimension, virtualReportSuite, scheduledJob, alert, classificationSet)
            componentIds : REQUIRED : List of component IDs to be retrieved
        """
        if componentType is None or componentIds is None:
            raise ValueError("Require a componentType and a list of componentIds")
        path = f"/componentmetadata/shares/component/search"
        data = {
            "componentType": componentType,
            "componentIds": componentIds
        }
        res = self.connector.postData(self.endpoint_company + path, data=data)
        data = res.get('content', [])
        lastPage = res.get('lastPage', True)
        if lastPage == False:
            params = {"page": 1}
            while lastPage == False:
                res = self.connector.postData(self.endpoint_company + path, data=data, params=params)
                data += res.get('content', [])
                lastPage = res.get('lastPage', True)
                params['page'] += 1
        return data
    
    def deleteShare(self, shareId: str = None) -> dict:
        """
        Delete a specific share.
        Arguments:
            shareId : REQUIRED : The share ID to be deleted
        """
        if shareId is None:
            raise ValueError("Require a share ID")
        path = f"/componentmetadata/shares/{shareId}"
        res = self.connector.deleteData(self.endpoint_company + path)
        return res
    
    def updateShare(self, shareId: str = None, data: dict = None) -> dict:
        """
        Update the share with a new definition via the PUT method.
        Definition following this patttern:
        [
            {
                "componentType": "{COMPONENT_TYPE}",
                "componentId": "{ID}",
                "shares": [
                {
                    "shareId": 11684456,
                    "shareToId": 622291,
                    "shareToType": "user",
                    "componentType": "{COMPONENT_TYPE}",
                    "componentId": "{ID}",
                    "shareToDisplayName": null
                }
                ]
            }
        ]
        Arguments:
            shareId : REQUIRED : The share ID to be updated
            data : REQUIRED : The data to be used for the update.
        """
        if shareId is None:
            raise ValueError("Require a share ID")
        if data is None or type(data) != dict:
            raise ValueError("Require a dictionary representing the share definition")
        path = f"/componentmetadata/shares"
        res = self.connector.putData(self.endpoint_company + path, data=data)
        return res
    
    def getCloudLocations(self,accountUuid:str=None,application:str=None,limit:int=1000)->list:
        """
        Returns the list of all cloud Locations for a specified organization.
        Arguments:
            accountUuid : OPTIONAL : The account UUID to filter the locations (default None)
            application : OPTIONAL : The application to filter the locations. Possible values: "TAXONOMIST", "DATA_WAREHOUSE", "DATA_FEED"
            limit : OPTIONAL : The number of items to be returned (default 1000)
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getCloudLocations")
        path = f"/export_locations/analytics/exportlocations/location"
        params = {"limit": limit}
        if accountUuid is not None:
            params['accountUuid'] = accountUuid
        if application is not None:
            params['application'] = application
        res = self.connector.getData(self.endpoint_company + path)
        data = res.get('content', [])
        last = res.get('last', True)
        while last == False:
            params = {"page": 1}
            res = self.connector.getData(self.endpoint_company + path, params=params)
            data += res.get('content', [])
            last = res.get('last', True)
            params['page'] += 1
        return data
    
    def getCloudLocationProperties(self, accountType: str = None) -> dict:
        """
        Returns the list of properties that can be used for the definition in the createCloudLocation method.
        Arguments:
        accountType : REQUIRED : The type of account. Possible values: email, ftp, sftp, gcp, azure, azure_rbac, azure_sas, s3, s3_role_arn
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getCloudLocationProperties")
        if accountType is None:
            raise ValueError("Require a location type")
        if accountType not in ["email", "ftp", "sftp", "gcp", "azure", "azure_rbac", "azure_sas", "s3", "s3_role_arn"]:
            raise ValueError("Invalid account type. Possible values: email, ftp, sftp, gcp, azure, azure_rbac, azure_sas, s3, s3_role_arn")
        properties_definition = {
            "email": {
                "to": "exampleuser@example.com"
            },
            "ftp":{
                "hostname": "string",
                "username": "string",
                "port": 21
            },
            "sftp":{
                 "hostname": "string",
                    "username": "string",
                    "port": 22,
                    "uploadTemporaryFile": True
            },
            "gcp": {
                "projectId": "exampleprojectId"
            },
            "azure":{
                "accountName": "string"
            },
            "azure_rbac": {
                "appId": "string",
                "tenantId": "string"
            },
            "azure_sas": {
                "appId": "string",
                "tenantId": "string",
                "keyVaultURI": "string",
                "keyVaultSecretName": "string"
            },
            "s3": {},
            "s3_role_arn": {
                "roleARN": "arn:aws:iam::{CUSTOMER_ACCOUNT_ID}:role/{ROLE ARN}",
                "userARN": "arn:aws:iam::{SERVICE_ACCOUNT_ID}:user/{USER ARN}"
            }
        }
        return properties_definition[accountType]
    
    def getCloudAccounts(self,accountType:str=None)->list:
        """
        Returns the list of all cloud accounts for the company.
        Arguments:
            accountType : OPTIONAL : The type of the account to filter the accounts. Possible values: "s3", "GCS", "ADLS", "AZURE_BLOB" (default None)
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getCloudAccounts")
        path = f"/export_locations/analytics/exportlocations/account"
        params = {}
        if accountType is not None:
            if accountType not in ["s3", "GCS", "ADLS", "AZURE_BLOB"]:
                raise ValueError("Invalid account type. Possible values: s3, GCS, ADLS, AZURE_BLOB")
            params['type'] = accountType
        res = self.connector.getData(self.endpoint_company + path)
        data = res.get('content', [])
        last = res.get('last', True)
        while last == False:
            params = {"page": 1}
            res = self.connector.getData(self.endpoint_company + path, params=params)
            data += res.get('content', [])
            last = res.get('last', True)
            params['page'] += 1
        return data
    
    def getCloudAccount(self, uuid: str = None) -> dict:
        """
        Get a specific cloud account by its UUID.
        Arguments:
            uuid : REQUIRED : The UUID of the cloud account
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getCloudAccount")
        if uuid is None:
            raise ValueError("Require a cloud account UUID")
        path = f"/export_locations/analytics/exportlocations/account/{uuid}"
        res = self.connector.getData(self.endpoint_company + path)
        return res
    
    def updateCloudAccount(self, uuid: str = None, data: dict = None) -> dict:
        """
        Update a specific cloud account by its UUID using the PUT method.
        Arguments:
            uuid : REQUIRED : The UUID of the cloud account
            data : REQUIRED : The data to be used for the update.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting updateCloudAccount")
        if uuid is None:
            raise ValueError("Require a cloud account UUID")
        if data is None or type(data) != dict:
            raise ValueError("Require a dictionary representing the cloud account definition")
        path = f"/export_locations/analytics/exportlocations/account/{uuid}"
        res = self.connector.putData(self.endpoint_company + path, data=data)
        return res

    def createCloudLocation(self, 
                            name: str = None,
                            locType:str=None,
                            properties:dict=None,
                            accountUuid: str = None, 
                            application: str = None,
                            shareTo:str = None,
                            description: str = None,
        )-> dict:
        """
        Create a new cloud location for the company.
        Arguments:
            name : REQUIRED : The name of the cloud location
            locType : REQUIRED : The type of the location, possible values: "s3", "GCS", "ADLS", "AZURE_BLOB"
            properties : REQUIRED : The properties of the location. 
                See getCloudLocationProperties for the properties to be used.
            accountUuid : OPTIONAL : The account UUID to be used (default None)
            application : OPTIONAL : The application to be used, possible values: "TAXONOMIST", "DATA_WAREHOUSE", "DATA_FEED" (default None)
            shareTo : OPTIONAL : The user or group to share the location with (default None)
            description : OPTIONAL : A description for the cloud location (default None)
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createCloudLocation")
        if name is None or locType is None or properties is None or accountUuid is None:
            raise ValueError("Require a name, accountUuid, locType and properties for the cloud location")
        path = f"/export_locations/analytics/exportlocations/location"
        data = {
            "name": name,
            "locType": locType,
            "properties": properties,
            "accountUuid": accountUuid,
            "application": application
        }
        if shareTo is not None:
            data['shareTo'] = shareTo
        if description is not None:
            data['description'] = description
        res = self.connector.postData(self.endpoint_company + path, data=data)
        return res
    
    def createCloudAccount(self,
                            name: str = None,
                            description:str = None,
                            accountType: str = None,
                            properties: dict = None,
                            ) -> dict:
        """
        Create a new cloud account for the company.
        Arguments:
            name : REQUIRED : The name of the cloud account
            description : OPTIONAL : A description for the cloud account (default None)
            accountType : REQUIRED : The type of the account, possible values: "s3", "GCS", "ADLS", "AZURE_BLOB"
            properties : REQUIRED : The properties of the account. 
                See getCloudLocationProperties for the properties to be used.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createCloudAccount")
        if name is None or accountType is None or properties is None:
            raise ValueError("Require a name, accountType and properties for the cloud account")
        path = f"/export_locations/analytics/exportlocations/account"
        data = {
            "name": name,
            "description": description,
            "type": accountType,
            "accountProperties": properties
        }
        res = self.connector.postData(self.endpoint_company + path, data=data)
        return res


    def getCloudLocation(self, uuid: str = None) -> dict:
        """
        Get a specific cloud location by its UUID.
        Arguments:
            uuid : REQUIRED : The UUID of the cloud location
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getCloudLocation")
        if uuid is None:
            raise ValueError("Require a cloud location UUID")
        path = f"/export_locations/analytics/exportlocations/location/{uuid}"
        res = self.connector.getData(self.endpoint_company + path)
        return res
    
    def updateCloudLocation(self, uuid: str = None, data: dict = None) -> dict:
        """
        Update a specific cloud location by its UUID using the PUT method.
        Arguments:
            uuid : REQUIRED : The UUID of the cloud location
            data : REQUIRED : The data to be used for the update.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting updateCloudLocation")
        if uuid is None:
            raise ValueError("Require a cloud location UUID")
        if data is None or type(data) != dict:
            raise ValueError("Require a dictionary representing the cloud location definition")
        path = f"/export_locations/analytics/exportlocations/location/{uuid}"
        res = self.connector.putData(self.endpoint_company + path, data=data)
        return res

    def deleteCloudLocation(self, uuid: str = None) -> dict:
        """
        Delete a specific cloud location by its UUID.
        Arguments:
            uuid : REQUIRED : The UUID of the cloud location
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteCloudLocation")
        if uuid is None:
            raise ValueError("Require a cloud location UUID")
        path = f"/export_locations/analytics/exportlocations/location/{uuid}"
        res = self.connector.deleteData(self.endpoint_company + path)
        return res

    def deleteCloudAccount(self, uuid: str = None) -> dict:
        """
        Delete a specific cloud account by its UUID.
        Arguments:
            uuid : REQUIRED : The UUID of the cloud account
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteCloudAccount")
        if uuid is None:
            raise ValueError("Require a cloud account UUID")
        path = f"/export_locations/analytics/exportlocations/account/{uuid}"
        res = self.connector.deleteData(self.endpoint_company + path)
        return res
    
    def getS3RoleARN(self, uuid: str = None, ) -> dict:
        """
        Get the S3 Role ARN information.
        Arguments:
            uuid : REQUIRED : The UUID of the cloud account
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getS3RoleARN")
        if uuid is None:
            raise ValueError("Require a cloud account UUID")
        path = f"/export_locations/analytics/exportlocations/account/{uuid}"
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def getClassificationDatasets(self, rsid: str = None) -> dict:
        """
        Retrieve all the datasets associated with a specific reportSuites
        Arguments:
            rsid : REQUIRED : Report Suite ID
        """
        if rsid is None:
            raise ValueError("Require a reportSuite ID")
        if self.loggingEnabled:
            self.logger.debug(f"starting getClassificationDatasets")
        path = f"/classifications/datasets/compatibilityMetrics/{rsid}"
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def getClassificationDataset(self, datasetId: str = None) -> dict:
        """
        Get a classification dataset by its id.
        Argumnents:
            datasetId : REQUIRED : Classification Dataset ID
        """
        if datasetId is None:
            raise ValueError("DataSet ID")
        if self.loggingEnabled:
            self.logger.debug(f"starting getClassificationDataset")
        path = f"/classifications/datasets/{datasetId}"
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def getClassificationTemplate(self, datasetId: str = None) -> dict:
        """
        Return the template to be filled by classification file for a specific dataset.
        Arguments:
            datasetId : REQUIRED : Dataset ID
        """
        if datasetId is None:
            raise ValueError("datasetId is required")
        if self.loggingEnabled:
            self.logger.debug(f"starting getClassificationTemplate")
        path = f"/classifications/datasets/template/{datasetId}"
        res_text= self.connector.getData(self.endpoint_company + path, format='txt')
        df = pd.read_csv(io.StringIO(res_text), sep="\t")
        return df

    def getClassificationJobs(self, datasetId: str = None, n_results: int = 20) -> list:
        """
        Returns a list of jobs done for classification of a specific dataset.
        Arguments:
            datasetId : REQUIRED : The datasetId to be looked for
            n_results : OPTIONAL : Total amount of result to be returned
        """
        if datasetId is None:
            raise ValueError("A datasetId is required")
        if self.loggingEnabled:
            self.logger.debug(f"starting getClassificationJobs")
        path = f"/classifications/job/byDataset/{datasetId}"
        params = {"page": 0, "size": 10}
        res = self.connector.getData(self.endpoint_company + path, params=params)
        data = res.get('content')
        last = res.get('last', False)
        if last == False:
            params['page'] += 1
            res = self.connector.getData(self.endpoint_company + path, params=params)
            data += res.get('content', [])
            last = res.get('last', False)
            if last != True:
                if len(data) >= n_results:
                    last = True
        return data

    def getClassificationJob(self, jobId: str = None) -> dict:
        """
        Get a specific classification job information
        Arguments:
            jobId : REQUIRED : The job ID to be retrieved
        """
        if jobId is None:
            raise ValueError('Required a Job ID')
        if self.loggingEnabled:
            self.logger.debug(f"starting getClassificationJob")
        path = f"/classifications/job/{jobId}"
        res = self.connector.getData(self.endpoint_company + path)
        return res

    def deleteClassification(self, datasetId: str = None) -> dict:
        """
        Delete a specific dataset for classification.
        Argument:
            datasetId : REQUIRED : The classification dataset to delete
        """
        if datasetId is None:
            raise ValueError("Require a Dataset Id")
        if self.loggingEnabled:
            self.logger.debug(f"starting deleteClassification for datasetId {datasetId}")
        path = f"/classifications/datasets/{datasetId}"
        res = self.connector.deleteData(self.endpoint_company + path)
        return res

    def createImportClassificationJob(self,datasetId:str=None,import_def:dict=None,data:list=None,dataFormat:str='json',jobName:str='aanalytics2',delimiter:str=",",encoding:str="UTF8")->dict:
        """
        Create API import job entity on classification dataset, need to upload file after this API call
        Arguments:
            datasetId : REQUIRED : The datasetId to be used
            import_def : OPTIONAL : The full definition to be used for the job.
            dataFormat : OPTIONAL : If you want to specify another type of file to import (default "json",possible "tab" or "tsv")
            jobName : OPTIONAL : Job Name to be given
            delimiter : OPTIONAL : The delimiter of lists
            encoding : OPTIONAL : Encoding to be used (default UTF8)
            data : OPTIONAL : The data to be used for the import when using the different parameters (other than import_def)
        """
        if datasetId is None:
            raise ValueError("Require a datasetId")
        path = f"/classifications/job/import/createApiJob/{datasetId}"
        if self.loggingEnabled:
            self.logger.debug(f"starting createImportClassificationJob for datasetId {datasetId}")
        if import_def is not None and type(import_def) == dict:
            res = self.connector.postData(self.endpoint_company+path,data=import_def)
            return res
        dataPayload = {
            "dataFormat": dataFormat,
            "encoding": encoding,
            "jobName": jobName,
            "listDelimiter": delimiter,
            "source": "aanalytics2 API Upload",
            "keyOptions": {
                "byte_length": 0,
                "type": "string",
                "overwrite": True
            },
            "data": data
            }
        res = self.connector.postData(self.endpoint_company+path,data=dataPayload)
        return res

    def commitImportClassificationJob(self,jobId:str=None)->dict:
        """
        Commit the API classification job uploaded. 
        Arguments:
            jobId : REQUIRED : The job ID to commit
        """
        if jobId is None:
            raise ValueError("Require the Job ID to be provided")
        path = f"/classifications/job/import/commitApiJob/{jobId}"
        res = self.connector.postData(self.endpoint_company+path)
        return res


    def importClassificationJSON(self, datasetId: str = None, jobName: str = "aanalytics2 upload", data: list = None,
                             emailNotification: Union[str, list] = None) -> dict:
        """
        Import data in a JSON/dictionary format when less than 50Mb of data.
        Arguments:
            datasetId : REQUIRED : The dataset ID to upload the data to
            jobName : OPTIONAL : if you want to name your upload
            data : REQUIRED : the data to be uploaded in the following format:
            [
                {
                "key": "KeyYYYY0730-json1",
                "data": {
                    "Column1": "value",
                    "Colume2": "value",
                    "Column3": "value",
                    }
                }
            ]
            emailNotification : OPTIONAL : If you want to send an email to a specific person when classification is completed.
                such as: ["myemail@company.com"]
        """
        if datasetId is None:
            raise ValueError("Required a Dataset ID")
        if data is None or type(data) != list:
            raise ValueError("Required data as a list")
        if type(emailNotification) == str:
            emailNotification = [emailNotification]
        path = f"/classifications/job/import/json/{datasetId}"
        classData = {
            "dataFormat": "json",
            "encoding": "UTF8",
            "jobName": jobName,
            "notifications": [
                {
                    "method": "email",
                    "state": "completed",
                    "recipients": emailNotification
                }
            ],
            "listDelimiter": ",",
            "source": "Direct API Upload",
            "keyOptions": {
                "byte_length": 0,
                "type": "string"
            },
            "data": data
        }
        res = self.connector.postData(self.endpoint_company + path, data=classData)
        return res

    def importClassificationFile(self,jobId:str=None,filepath:str=None,filename:str="classification_import")->dict:
        """
        Import the file to the classification dataset.
        Arguments:
            jobId : REQUIRED : The job ID to upload the file to
            filepath : REQUIRED : The path to your file such as "test_classification.tsv"
            filename : OPTIONAL : The file name that is to be sent
        """
        if filepath is None:
            raise ValueError("Require a file path")
        if jobId is None:
            raise ValueError("Require a job ID")
        path = f"/classifications/job/import/uploadFile/{jobId}"
        with open(filepath,'rb') as f:
            files = {
                filename : f.read(),
            }
        privateHeader = deepcopy(self.header)
        privateHeader["Content-Type"] = "multipart/form-data"
        res = self.connector.putData(self.endpoint_company+path, files=files,headers=privateHeader)
        return res


    def createExportClassification(self,
                                   datasetId: str = None,
                                   jobName: str = "aanalytics2 export",
                                   rowLimit: int = 50000,
                                   dataFormat: str = "json",
                                   offset: int = 0,
                                   columns: list = None,
                                   keys: list = None,
                                   stateNotification: str = None,
                                   emailNotification: Union[str, list] = None,
                                   dateFilterStart: str = None,
                                   dateFilterEnd: str = None) -> dict:
        """
        Create an export classification file. The job ID returned can be used with the method: exportClassificationFile.
        Arguments:
            datasetId : REQUIRED : The datasetId to be exported
            jobName : OPTIONAL : If you want to set a specific name for the export
            rowLimit : OPTIONAL : Maximum number of rows to export
            dataFormat : OPTIONAL : one of the following value: "json" (default), "tsv", "tab"
            offset : OPTIONAL : The position in the dataset of a particular record (default 0)
            columns : OPTIONAL : list of columns to be exporte, ex : ["column1"]
            keys : OPTIONAL : if you want to export specific list of keys, ex : ["key1","key2"]
            stateNotification : OPTIONAL : If you want to set a notification for one of the value: "created", "queued", "validated", "failed_validation", "processing", "done_processing", "failed_processing","completed".
            emailNotification : OPTIONAL : if you want to inform an email address for the state selected
            dateFilterStart : OPTIONAL : Find the first value starting a specific date, ex : "YYYY-12-07T22:29:07.446Z"
            dateFilterEnd : OPTIONAL : The last value in the date filter, ex : "YYYY-12-07T22:29:07.446Z"
        """
        if datasetId is None:
            raise ValueError("A datasetId is required")
        path = f"/classifications/job/export/{datasetId}"
        data = {
            "dataFormat": dataFormat,
            "encoding": "UTF8",
            "jobName": jobName,
            "listDelimiter": ",",
            "source": "Direct API Upload",
            "rowLimit": rowLimit,
            "offset": offset,
        }
        if stateNotification is not None and emailNotification is not None:
            notificationData = [{
                "method": "email",
                "state": stateNotification,
                "recipients": emailNotification
            }]
            data['notifications'] = notificationData
        if columns is not None:
            if type(columns) == str:
                columns = list(columns)
            data['columns'] = columns
        if keys is not None:
            if type(keys) == str:
                keys = list(keys)
            data['keys'] = keys
        if dateFilterStart is not None:
            data["dateFilterStart"] = dateFilterStart
        if dateFilterEnd is not None:
            data["dateFilterEnd"] = dateFilterEnd
        res = self.connector.postData(self.endpoint_company + path, data=data)
        return res

    def getExportClassificationFile(self, jobId: str = None,fileName: str = None,listFile:bool=False) -> dict:
        """
        Retrieve the file based on the job ID created and possibly the filename.
        Arguments:
            jobId : REQUIRED : The job ID
            fileName : OPTIONAL : If the filename is provided.
            listFile : OPTIONAL : Boolean if you want to retrieve a list of export file
        """
        classFile=True
        if jobId is None:
            raise ValueError("Job ID is required")
        path = f"/classifications/job/export/file/{jobId}"
        if fileName is not None:
            path = f"{path}/{fileName}"
        elif listFile:
            path = f"{path}/list"
            classFile = False
        res = self.connector.getData(self.endpoint_company + path,classFile=classFile)
        return res
    
    def getAlerts(self, definition: bool = False, format: str = "df") -> JsonListOrDataFrameType:
        """
        Get Alerts.
        Arguments:
            includeType : OPTIONAL : By default gets all Alerts. (default "all")
                You can specify e.g. "shared" to get only the ones shared to you.
            definition : OPTIONAL : Gets the full definition per Alert with used segments, metrics, and operators
            format : OPTIONAL : Define the format you want to output the result. Default "df" for dataframe, other option "raw"
        """
        if self.loggingEnabled:
            self.logger.debug(f"Starting getAlerts")
        params = {"includeType": "all",
                  "pagination": True,
                  "locale": "en_US",
                  "page": 0,
                  "limit": 1000,
                  }
        if definition:
            params["expansion"] = "definition"
        path = self._getAlerts
        res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
        if res.get("content") is None:
            raise Exception(f"Get Alerts Job had no content in response. Parameters were: {params}")
        # get Alerts into Data Frame
        data = res.get("content")
        last_page = res.get("lastPage", True)
        # iterate through pages if not on last page yet
        while last_page == False:
            if self.loggingEnabled:
                self.logger.debug(f"last_page is {last_page}, next round")
            params["page"] += 1
            res = self.connector.getData(self.endpoint_company + path, params=params, headers=self.header)
            data += res.get("content")
            last_page = res.get("lastPage", True)
        if format == "df":
            df = pd.DataFrame(data)
            return df
        return data

    def getAlert(self, alertId: str) -> dict:
        """
        gets an individual Alert as a dictionary
        Arguments:
            alertId : REQUIRED : Alert ID to be retrieved
        """
        if alertId is None:
            raise ValueError("alertId is required")
        path = f"{self._getAlerts}/{alertId}"
        res = self.connector.getData(self.endpoint_company + path, headers=self.header)
        return res

    def updateAlert(self, alertId: str = None, data: dict = None) -> dict:
        """
        Wrapper for all methods to update an Alert.
        Arguments:
            alertId : REQUIRED : Alert ID to change
            data : REQUIRED : Parameters to change
        """
        if alertId is None:
            raise ValueError("Require an alert ID")
        if data is None:
            raise ValueError("Require the data to be passed for update")
        path = f"{self._getAlerts}/{alertId}"
        return self.connector.putData(self.endpoint_company + path, data=data, headers=self.header)

    def disableAlert(self, alertId: str = None) -> dict:
        """
        Disable an Alert.
        Arguments:
            alertId : REQUIRED : Alert ID to disable
        """
        if alertId is None:
            raise ValueError("Alert ID is required")
        return self.updateAlert(alertId=alertId, data={"isDisabled": True})

    def enableAlert(self, alertId: str = None) -> dict:
        """
        Enable an Alert.
        Arguments:
            alertId : REQUIRED : Alert ID to enable
        """
        if alertId is None:
            raise ValueError("Require an alert ID")
        return self.updateAlert(alertId=alertId, data={"isDisabled": False})

    def deleteAlert(self, alertId: str=None) -> int:
        """
        Delete an Alert. Returns 200 if successful.
        Arguments:
            alertId : REQUIRED : ID of Alert to delete
        """
        if alertId is None:
            raise ValueError("Alert ID should be provided")
        path = f"{self._getAlerts}/{alertId}"
        return self.connector.deleteData(self.endpoint_company + path, headers=self.header)

    def renewAlerts(self, alertIds: list=None) -> list:  # todo
        """
        Renew a list of Alerts. Returns a list of dictionaries with the status per Alert ID.
        Arguments:
            alertId : REQUIRED : IDs of Alerts to renew
        """
        if alertIds is None:
            raise ValueError("Require alertIds list to be passed")
        if type(alertIds) != list:
            raise TypeError("alertIds must be a list")
        path = f"{self._getAlerts}/reenable"
        return self.connector.putData(self.endpoint_company + path, data=alertIds, headers=self.header)
    
    def getDataFeeds(self, rsid:str=None) -> list:
        """
        Retrieve all data feeds for the company.
        Arguments:
            rsid : REQUIRED : Report Suite ID to filter the data feeds (default None)
        """
        if rsid is None:
            raise ValueError("Require a reportSuite ID")
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataFeeds")
        path = f"/data_feed/datafeeds"
        params = {"rsid": rsid}
        res = self.connector.getData(self.endpoint_company + path, params=params)
        data = res.get('data', [])
        return data
    
    def getDataFeed(self, datafeedId: str = None) -> dict:
        """
        Retrieve a specific data feed by its ID.
        Arguments:
            datafeedId : REQUIRED : The data feed ID to be retrieved
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataFeed")
        if datafeedId is None:
            raise ValueError("Require a data feed ID")
        path = f"/data_feed/datafeed/{datafeedId}"
        res = self.connector.getData(self.endpoint_company + path)
        return res
    
    def updateDataFeed(self, 
                       datafeedId: str = None,
                       status : str = None, 
                       columnPreset: int = None,
                       notes : str = None,
                       dynamicLookups: bool = None,
                       replaceEscapedChars: bool = None,
                       schedule : dict = None,
                       delivery : dict = None,
                       lateHit : dict = None,
                       packaging : dict = None
                       ) -> dict:
        """
        Update a specific data feed by its ID using the PUT method.
        It can update the status, or any of the data feed attributes allowed to be changed.
        Arguments:
            datafeedId : REQUIRED : The data feed ID to be updated
            status : OPTIONAL : changing the status to one of the following value: "active", "canceled" and "hold"
            columnPreset : OPTIONAL : Integer value representing the column preset
            notes : OPTIONAL : Notes to be added to the data feed
            dynamicLookups : OPTIONAL : Boolean to enable/disable dynamic lookups.
            replaceEscapedChars : OPTIONAL : Boolean to enable/disable replacing escaped characters.
            schedule : OPTIONAL : Dictionary representing the schedule to be used.
                example: {"startDate": "string",
                    "endDate": "string", // can be replaced
                    "interval": "string",
                    "delay": 0} // can be replaced 
            delivery : OPTIONAL : Dictionary representing the delivery to be used.
                example: {"cloudLocationUUID": "string",
                        "notificationEmail": ["string"]}
            lateHit : OPTIONAL : Dictionary representing the late hit configuration.
                example: {"enabled": True,
                    "lookback": 0}
            packaging : OPTIONAL : Dictionary representing the packaging configuration.
                example: {"type": 'flat' or 'chunked',
                            "chunkSize": 0, // Integer representing the chunk size in MB
                            "compression": 'gzip' or 'zip',
                            "manifest":  'no-file' or 'fin-file' or 'manifest-file', // representing the manifest type
                            "noDataManifest": True} // Boolean to enable/disable no data manifest
        """
        if datafeedId is None:
            raise ValueError("Require a data feed ID")
        if self.loggingEnabled:
            self.logger.debug(f"starting updateDataFeed")
        path = f"/data_feed/datafeed/{datafeedId}"
        params = {}
        if status is not None and status in ["active", "canceled", "hold"]:
            params['status'] = status
            path = f"{path}/status"
            res = self.connector.putData(self.endpoint_company + path, params=params)
            return res
        data = {}
        if columnPreset is not None:
            data['columnPreset'] = columnPreset
        if notes is not None:
            data['notes'] = notes
        if dynamicLookups is not None:
            data['dynamicLookups'] = dynamicLookups
        if replaceEscapedChars is not None:
            data['replaceEscapedChars'] = replaceEscapedChars
        if schedule is not None:
            data['schedule'] = schedule
        if delivery is not None:
            data['delivery'] = delivery
        if lateHit is not None:
            data['lateHit'] = lateHit
        if packaging is not None:
            data['packaging'] = packaging
        res = self.connector.putData(self.endpoint_company + path, data=data)
        return res

    def getDataFeedRequests(self,rsids:list=None,
                            feedsIds:list=None,
                            requestStates:str=None,
                            billingCustomerId:str=None,
                            useUtc:bool=False,
                            minRequestPeriodStartDate:str=None,
                            maxRequestPeriodStartDate:str=None,
                            minAttemptDate:str=None,
                            maxAttemptDate:str=None,
                            minCompletionDate:str=None,
                            maxCompletionDate:str=None,
                            minSubmittedDate:str=None,
                            maxSubmittedDate:str=None,
                            limit:int=100
                            )->list:
        """
        This endpoint allows searching for datafeed requests using various filtering criteria.
        Arguments:
            rsids : OPTIONAL : List of Report Suite IDs to filter the requests (default None)
            feedIds : OPTIONAL : List of Data Feed IDs to filter the requests (default None)
            requestStates : OPTIONAL : Filter by request states [created, processing, completed]
            billingCustomerId: Filter by billing customer ID.
            useUtc: Indicates whether the date filters should use UTC (default=false).
            minRequestPeriodStartDate:Filter by request period start date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
            maxRequestPeriodStartDate: Filter by request period start date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
            minAttemptDate: Filter by attempt date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
            maxAttemptDate: Filter by attempt date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
            minCompletionDate: Filter by completion date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
            maxCompletionDate: Filter by completion date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
            minSubmittedDate: Filter by submission date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
            maxSubmittedDate: Filter by submission date range (ISO 8601 format with timezone (yyyy-MM-dd'T'HH:mm:ssXXX) or UTC (yyyy-MM-ddTHH:mm:ssZ))
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataFeedRequests")
        path = f"/data_feed/datafeed/requests/search"
        data = {}
        if rsids is not None:
            data['rsids'] = rsids
        if feedsIds is not None:
            data['feedsIds'] = feedsIds
        if requestStates is not None:
            data['requestStates'] = requestStates
        if billingCustomerId is not None:
            data['billingCustomerId'] = billingCustomerId
        if useUtc is not None:
            data['useUtc'] = useUtc
        if minRequestPeriodStartDate is not None:
            data['minRequestPeriodStartDate'] = minRequestPeriodStartDate
        if maxRequestPeriodStartDate is not None:
            data['maxRequestPeriodStartDate'] = maxRequestPeriodStartDate
        if minAttemptDate is not None:
            data['minAttemptDate'] = minAttemptDate
        if maxAttemptDate is not None:
            data['maxAttemptDate'] = maxAttemptDate
        if minCompletionDate is not None:
            data['minCompletionDate'] = minCompletionDate
        if maxCompletionDate is not None:
            data['maxCompletionDate'] = maxCompletionDate
        if minSubmittedDate is not None:
            data['minSubmittedDate'] = minSubmittedDate
        if maxSubmittedDate is not None:
            data['maxSubmittedDate'] = maxSubmittedDate
        data['limit'] = limit
        data['offset'] = 0
        res = self.connector.postData(self.endpoint_company + path,data=data)
        data = res.get('data', [])
        length_data_received = len(data)
        while length_data_received == limit:
            data['offset'] +=1
            res = self.connector.postData(self.endpoint_company + path,data=data)
            data += res.get('data', [])
            length_data_received = len(res.get('data', []))
        return data
    
    def createDataFeed(self,
                       name:str=None,
                       rsid:str=None,
                       columnPreset:int=1,
                       dynamicLookups:bool=False,
                       replaceEscapedChars:bool=False,
                       customerVisible:bool=True,
                       schedule:dict=None,
                       packaging:dict=None,
                       delivery:dict=None,
                       lateHits:dict=None,
                       note:str=None,
                       state:str='active',
                       dataFeedDefinition:dict=None
                        )->dict:
        """
        Create a datafeed based on the arguments used.
        See reference documentation for more information about the parameters here: https://developer.adobe.com/analytics-apis/docs/2.0/apis/data-feeds/#operation/create_1
        Arguments:
            name : REQUIRED : The name of the data feed
            rsid : REQUIRED : The report suite ID to be used
            columnPreset : OPTIONAL : Integer representing the column preset to be used (default 1)
            dynamicLookups : OPTIONAL : Boolean to enable/disable dynamic lookups (default False)
            replaceEscapedChars : OPTIONAL : Boolean to enable/disable replacing escaped characters (default False)
            customerVisible : OPTIONAL : Boolean to define if the data feed is customer visible (default True)
            schedule : OPTIONAL : Dictionary representing the schedule to be used.
                example: {"startDate": "2024-01-01T00:00:00Z",
                    "endDate": "string",
                    "interval": "daily" or "hourly"(default),
                    "delay": 0}
            packaging : OPTIONAL : Dictionary representing the packaging configuration.
                example: {"type": 'flat' or 'chunked',
                            "chunkSize": 0, // Integer representing the chunk size in MB
                            "compression": 'gzip' or 'zip',
                            "manifest":  'no-file' or 'fin-file' or 'manifest-file', // representing the manifest type
                            "noDataManifest": True} // Boolean to enable/disable no data manifest
            delivery : OPTIONAL : Dictionary representing the delivery to be used.
                example: {"cloudLocationUUID": "string",
                        "notificationEmail": ["string"]}
            lateHits : OPTIONAL : Dictionary representing the late hit configuration.
                example: {"enabled": True,
                    "lookback": 0}
            note : OPTIONAL : Notes to be added to the data feed
            state : OPTIONAL : The status of the data feed to be created. One of the following value: "active", "created" and "hold" (default "active")
            dataFeedDefinition : OPTIONAL : The full dictionary representing the data feed definition.
                example: {
                    "feedName": "string",
                    "rsid": "string",
                    "schedule": {"startDate": "2024-01-01T00:00:00Z"},
                    "delivery": {"cloudLocationUUID": "string"}
                }
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting createDataFeed")
        path = f"/data_feed/datafeed"
        if dataFeedDefinition is not None:
            data = dataFeedDefinition
            res = self.connector.postData(self.endpoint_company + f"/data_feed/datafeed", data=data)
        else:
            if name is None:
                raise ValueError("Require a name for the data feed")
            if rsid is None:
                raise ValueError("Require a report suite ID")
            if schedule is None:
                raise ValueError("Require a schedule definition")
            if delivery is None:
                raise ValueError("Require a delivery definition")
            data = {}
            data['feedName'] = name
            data['rsid'] = rsid
            data['columnPreset'] = columnPreset
            data['dynamicLookups'] = dynamicLookups
            data['replaceEscapedChars'] = replaceEscapedChars
            data['customerVisible'] = customerVisible
            data['schedule'] = schedule
            data['delivery'] = delivery
            if packaging is not None:
                data['packaging'] = packaging
            if note is not None:
                data['notes'] = note
            if lateHits is not None:
                data['lateHit'] = lateHits
            if state in ['active', 'created', 'hold']:
                data['status'] = state
            res = self.connector.postData(self.endpoint_company + path, data=data)
        return res

    def reprocessDataFeedRequest(self,feedId:int=None,requestId:str=None)->dict:
        """
        Reprocess a specific data feed request by its ID.
        Arguments:
            requestId : REQUIRED : The data feed request ID to be reprocessed
        """
        if feedId is None:
            raise ValueError("Require a data feed ID")
        if requestId is None:
            raise ValueError("Require a data feed request ID")
        if self.loggingEnabled:
            self.logger.debug(f"starting reprocessDataFeedRequest")
        path = f"/data_feed/datafeed/{feedId}/{requestId}/reprocess"
        res = self.connector.putData(self.endpoint_company + path)
        return res
    
    def resendDataFeedRequest(self,feedId:int=None,requestId:str=None)->dict:
        """
        Resend a specific data feed request by its ID.
        Arguments:
            requestId : REQUIRED : The data feed request ID to be resent
        """
        if feedId is None:
            raise ValueError("Require a data feed ID")
        if requestId is None:
            raise ValueError("Require a data feed request ID")
        if self.loggingEnabled:
            self.logger.debug(f"starting resendDataFeedRequest")
        path = f"/data_feed/datafeed/{feedId}/{requestId}/resend"
        res = self.connector.putData(self.endpoint_company + path)
        return res
    
    def getDataFeedColumnNames(self)->list:
        """
        Retrieve the column names available for data feeds.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getDataFeedColumns")
        path = f"/data_feed/columnNames/all"
        res = self.connector.getData(self.endpoint_company + path)
        data = res.get('data', [])
        return data
    
    def createColumnPreset(self,name:str=None,rsid:str=None,columnNames:list=None)->dict:
        """
        Create a column preset for data feeds.
        Arguments:
            name : REQUIRED : The name of the column preset
            rsid : REQUIRED : The report suite ID to be used
            columnNames : OPTIONAL : List of column names to be included in the preset such as [{'name': 'column_name1'},{'name': 'column_name2'}]
        """
        if name is None:
            raise ValueError("Require a name for the column preset")
        if rsid is None:
            raise ValueError("Require a report suite ID")
        if columnNames is None:
            raise ValueError("Require a list of column names")
        if self.loggingEnabled:
            self.logger.debug(f"starting createColumnPreset")
        path = f"/data_feed/columnPreset"
        params = {'rsid': rsid}
        data = {
            "name": name,
            "columnNames": columnNames
        }
        res = self.connector.postData(self.endpoint_company + path, data=data,params=params)
        return res
    
    def getColumnPreset(self,rsid:str=None,presetId:int=None)->list:
        """
        Retrieve a specific column preset by reportSuiteID or by its ID.
        Arguments:
            rsid : REQUIRED : The report suite ID to be used
            presetId : REQUIRED : The column preset ID to be retrieved
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting getColumnPreset")
        if presetId is not None:
            path = f"/data_feed/columnPreset/{presetId}"
            res = self.connector.getData(self.endpoint_company + path)
        elif rsid is not None:
            path = f"/data_feed/columnPresets"
            params = {'rsid': rsid}
            res = self.connector.getData(self.endpoint_company + path,params=params)
        return res
    

    def _dataDescriptor(self, json_request: dict):
        """
        read the request and returns an object with information about the request.
        It will be used in order to build the dataclass and the dataframe.
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting _dataDescriptor")
        obj = {}
        if json_request.get('dimension', None) is not None:
            obj['dimension'] = json_request.get('dimension')
        obj['filters'] = {'globalFilters': [], 'metricsFilters': {}}
        obj['rsid'] = json_request['rsid']
        metrics_info = json_request['metricContainer']
        obj['metrics'] = [metric['id'] for metric in metrics_info['metrics']]
        if 'metricFilters' in metrics_info.keys():
            metricsFilter = {metric['id']: metric['filters'] for metric in metrics_info['metrics'] if
                             len(metric.get('filters', [])) > 0}
            filters = []
            for metric in metricsFilter:
                for item in metricsFilter[metric]:
                    if 'segmentId' in metrics_info['metricFilters'][int(item)].keys():
                        filters.append(
                            metrics_info['metricFilters'][int(item)]['segmentId'])
                    if 'dimension' in metrics_info['metricFilters'][int(item)].keys():
                        filters.append(
                            metrics_info['metricFilters'][int(item)]['dimension'])
                    obj['filters']['metricsFilters'][metric] = set(filters)
        for fil in json_request['globalFilters']:
            if 'dateRange' in fil.keys():
                obj['filters']['globalFilters'].append(fil['dateRange'])
            if 'dimension' in fil.keys():
                obj['filters']['globalFilters'].append(fil['dimension'])
            if 'segmentId' in fil.keys():
                obj['filters']['globalFilters'].append(fil['segmentId'])
        return obj

    def _readData(
            self,
            data_rows: list,
            anomaly: bool = False,
            cols: list = None,
            item_id: bool = False
    ) -> pd.DataFrame:
        """
        read the data from the requests and returns a dataframe.
        Parameters:
            data_rows : REQUIRED : Rows that have been returned by the request.
            anomaly : OPTIONAL : Boolean to tell if the anomaly detection has been used.
            cols : OPTIONAL : list of columns names
        """
        if self.loggingEnabled:
            self.logger.debug(f"starting _readData")
        if cols is None:
            raise ValueError("list of columns must be specified")
        data_rows = deepcopy(data_rows)
        dict_data = {row.get('value', 'missing_value'): row['data'] for row in data_rows}
        if cols is not None:
            n_metrics = len(cols) - 1
        if item_id:  # adding the itemId in the data returned
            cols.append('item_id')
            for row in data_rows:
                dict_data[row.get('value', 'missing_value')].append(row['itemId'])
        if anomaly:
            # set full columns
            cols = cols + [f'{metric}-{suffix}' for metric in cols[1:] for suffix in
                           ['expected', 'UpperBound', 'LowerBound']]
            # add data to the dictionary
            for row in data_rows:
                for item in range(n_metrics):
                    dict_data[row['value']].append(
                        row.get('dataExpected', [0 for i in range(n_metrics)])[item])
                    dict_data[row['value']].append(
                        row.get('dataUpperBound', [0 for i in range(n_metrics)])[item])
                    dict_data[row['value']].append(
                        row.get('dataLowerBound', [0 for i in range(n_metrics)])[item])
        df = pd.DataFrame(dict_data).T  # require to transform the data
        df.reset_index(inplace=True, )
        df.columns = cols
        return df

    def getReport(
            self,
            json_request: Union[dict, str, IO, RequestCreator],
            limit: int = 1000,
            n_results: Union[int, str] = 1000,
            save: bool = False,
            item_id: bool = False,
            unsafe: bool = False,
            verbose: bool = False,
            debug=False,
            **kwargs,
    ) -> object:
        """
        Retrieve data from a JSON request.Returns an object containing meta info and dataframe.
        Arguments:
            json_request: REQUIRED : JSON statement that contains your request for Analytics API 2.0.
                The argument can be :
                - a dictionary : It will be used as it is.
                - a string that is a dictionary : It will be transformed to a dictionary / JSON.
                - a path to a JSON file that contains the statement (must end with ".json").
                - an instance of the RequestCreator class
            limit : OPTIONAL : number of result per request (defaut 1000)
            n_results : OPTIONAL : Number of result that you would like to retrieve. (default 1000)
                if you want to have all possible data, use "inf".
            item_id : OPTIONAL : Boolean to define if you want to return the item id for sub requests (default False)
            unsafe : OPTIONAL : If set to True, it will not check "lastPage" parameter and assume first request is complete.
                This may break the script or return incomplete data. (default False).
            save : OPTIONAL : If you would like to save the data within a CSV file. (default False)
            verbose : OPTIONAL : If you want to have comments displayed (default False)

        """
        if unsafe and verbose:
            print('---- running the getReport in "unsafe" mode ----')
        obj = {}

        if isinstance(json_request, RequestCreator):
            request = json_request.to_dict()
        elif type(json_request) == dict:
            request = json_request
        elif type(json_request) == str and '.json' not in json_request:
            try:
                request = json.loads(json_request)
            except:
                raise TypeError("expected a parsable string")
        elif '.json' in json_request:
            try:
                with open(Path(json_request), 'r') as file:
                    file_string = file.read()
                request = json.loads(file_string)
            except:
                raise TypeError("expected a parsable string")
        request['settings']['limit'] = limit
        # info for creating report
        data_info = self._dataDescriptor(request)
        if verbose:
            print('Request decrypted')
        obj.update(data_info)
        anomaly = request['settings'].get('includeAnomalyDetection', False)
        columns = [data_info['dimension']] + data_info['metrics']
        # preparing for the loop
        # in case "inf" has been used. Turn it to a number
        n_results = kwargs.get('n_result', n_results)
        n_results = float(n_results)
        if n_results != float('inf') and n_results < request['settings']['limit']:
            # making sure we don't call more than set in wrapper
            request['settings']['limit'] = n_results
        data_list = []
        last_page = False
        page_nb, count_elements, total_elements = 0, 0, 0
        if verbose:
            print('Starting to fetch the data...')
        while not last_page:
            timestamp = round(time.time())
            request['settings']['page'] = page_nb
            report = self.connector.postData(self.endpoint_company +
                                             self._getReport, data=request, headers=self.header)
            if verbose:
                print('Data received.')
            # Recursion to take care of throttling limit
            while report.get('status_code', 200) == 429 or report.get('error_code', None) == "429050":
                if verbose:
                    print('reaching the limit : pause for 50 s and entering recursion.')
                if debug:
                    with open(f'limit_reach_{timestamp}.json', 'w') as f:
                        f.write(json.dumps(report, indent=4))
                time.sleep(50)
                report = self.connector.postData(self.endpoint_company +
                                                 self._getReport, data=request, headers=self.header)
            if 'lastPage' not in report and unsafe == False:  # checking error when no lastPage key in report
                if verbose:
                    print(json.dumps(report, indent=2))
                    print('Warning : Server Error')
                    print(json.dumps(report))
                if debug:
                    with open(f'server_failure_request_{timestamp}.json', 'w') as f:
                        f.write(json.dumps(request, indent=4))
                    with open(f'server_failure_response_{timestamp}.json', 'w') as f:
                        f.write(json.dumps(report, indent=4))
                    if verbose:
                        print(
                            f'Warning : Save JSON request : server_failure_request_{timestamp}.json')
                        print(
                            f'Warning : Save JSON response : server_failure_response_{timestamp}.json')
                obj['data'] = pd.DataFrame()
                return obj
            # fallback when no lastPage in report
            last_page = report.get('lastPage', True)
            if verbose:
                print(f'last page status : {last_page}')
            if 'errorCode' in report.keys():
                if verbose:
                    print('Error with your statement \n' +
                          report['errorDescription'])
                return {report['errorCode']: report['errorDescription']}
            count_elements += report.get('numberOfElements', 0)
            total_elements = report.get(
                'totalElements', request['settings']['limit'])
            if total_elements == 0:
                obj['data'] = pd.DataFrame()
                if verbose:
                    print(
                        'Warning : No data returned & lastPage is False.\nExit the loop - no save file & empty dataframe.')
                if debug:
                    with open(f'report_no_element_{timestamp}.json', 'w') as f:
                        f.write(json.dumps(report, indent=4))
                if verbose:
                    print(
                        f'% of total elements retrieved. TotalElements: {report.get("totalElements", "no data")}')
                return obj  # in case loop happening with empty data, returns empty data
            if verbose and total_elements != 0:
                print(
                    f'% of total elements retrieved: {round((count_elements / total_elements) * 100, 2)} %')
            if last_page == False and n_results != float('inf'):
                if count_elements >= n_results:
                    last_page = True
            data = report['rows']
            data_list += deepcopy(data)  # do a deepcopy
            page_nb += 1
            if verbose:
                print(f'# of requests : {page_nb}')
        # return report
        df = self._readData(data_list, anomaly=anomaly,
                            cols=columns, item_id=item_id)
        if save:
            timestampReport = round(time.time())
            df.to_csv(f'report-{timestampReport}.csv', index=False)
            if verbose:
                print(
                    f'Saving data in file : {os.getcwd()}{os.sep}report-{timestampReport}.csv')
        obj['data'] = df
        if verbose:
            print(
                f'Report contains {(count_elements / total_elements) * 100} % of the available dimensions')
        return obj

    def _prepareData(
            self,
            dataRows: list = None,
            reportType: str = "normal",
    ) -> dict:
        """
        Read the data returned by the getReport and returns a dictionary used by the Workspace class.
        Arguments:
            dataRows : REQUIRED : data rows data from CJA API getReport
            reportType : REQUIRED : "normal" or "static"
        """
        if dataRows is None:
            raise ValueError("Require dataRows")
        data_rows = deepcopy(dataRows)
        expanded_rows = {}
        if reportType == "normal":
            for row in data_rows:
                expanded_rows[row["itemId"]] = [row["value"]]
                expanded_rows[row["itemId"]] += row["data"]
        elif reportType == "static":
            expanded_rows = data_rows
        return expanded_rows

    def _decrypteStaticData(
            self, dataRequest: dict = None, response: dict = None, resolveColumns: bool = False
    ) -> dict:
        """
        From the request dictionary and the response, decrypte the data to standardise the reading.
        """
        dataRows = []
        ## retrieve StaticRow ID and segmentID
        metric_filters = dataRequest["metricContainer"].get("metricFilters", [])
        static_row_filters = [
            metric_filter
            for metric_filter in metric_filters
            if metric_filter.get("id", "").startswith("STATIC_ROW_COMPONENT")
        ]

        if static_row_filters:
            tableSegmentsRows = {}
            for metric_filter in static_row_filters:
                if "dateRange" in metric_filter:
                    value = metric_filter["dateRange"]
                elif "dateRangeId" in metric_filter:
                    value = metric_filter["dateRangeId"]
                elif "segmentId" in metric_filter:
                    value = metric_filter["segmentId"]
                else:
                    raise ValueError(
                        f"Unsupported static-row filter: {metric_filter!r}"
                    )

                tableSegmentsRows[metric_filter["id"]] = value
        else:
            tableSegmentsRows = {
                metric_filter["id"]: metric_filter["segmentId"]
                for metric_filter in metric_filters
            }
        ## retrieve place and segmentID
        segmentApplied = {}
        for obj in dataRequest["metricContainer"]["metricFilters"]:
            if obj["id"].startswith("STATIC_ROW") == False:
                if obj["type"] == "breakdown":
                    segmentApplied[obj["id"]] = f"{obj['dimension']}:::{obj['itemId']}"
                elif obj["type"] == "segment":
                    segmentApplied[obj["id"]] = obj["segmentId"]
                elif obj["type"] == "dateRange":
                    segmentApplied[obj["id"]] = obj.get("dateRange", obj.get("dateRangeId"))
        ### table columnIds and StaticRow IDs
        tableColumnIds = {
            obj["columnId"]: obj["filters"][0]
            for obj in dataRequest["metricContainer"]["metrics"]
        }
        ### create relations for metrics with Filter on top
        filterRelations = {
            obj["filters"][0]: obj["filters"][1:]
            for obj in dataRequest["metricContainer"]["metrics"]
            if len(obj["filters"]) > 1
        }
        staticRows = set(val for val in tableSegmentsRows.values())
        nb_rows = len(staticRows)  ## define  how many segment used as rows
        nb_columns = int(
            len(dataRequest["metricContainer"]["metrics"]) / nb_rows
        )  ## use to detect rows
        staticRows = set(val for val in tableSegmentsRows.values())
        staticRowsNames = []
        for row in staticRows:
            if (isinstance(row, str) and len(row) > 1 and row.startswith("s") and row[1].isdigit()):
                filter = self.Segment(row)
                staticRowsNames.append(filter["name"])
            else:
                staticRowsNames.append(row)
        if resolveColumns:
            staticRowDict = {
                row: self.getSegment(rowName).get('name', rowName) for row, rowName in zip(staticRows, staticRowsNames)
            }
        else:
            staticRowDict = {
                row: rowName for row, rowName in zip(staticRows, staticRowsNames)
            }
        ### metrics
        dataRows = defaultdict(list)
        for row in staticRowDict:  ## iter on the different static rows
            for column, data in zip(
                    response["columns"]["columnIds"], response["summaryData"]["totals"]
            ):
                if tableSegmentsRows[tableColumnIds[column]] == row:
                    ## check translation of metricId with Static Row ID
                    if row not in dataRows[staticRowDict[row]]:
                        dataRows[staticRowDict[row]].append(row)
                    dataRows[staticRowDict[row]].append(data)
                ## should ends like : {'segmentName' : ['STATIC',123,456]}
        return nb_columns, tableColumnIds, segmentApplied, filterRelations, dataRows

    def getReport2(
            self,
            request: Union[dict, IO, RequestCreator] = None,
            limit: int = 20000,
            n_results: Union[int, str] = "inf",
            allowRemoteLoad: str = "default",
            useCache: bool = True,
            useResultsCache: bool = False,
            includeOberonXml: bool = False,
            includePredictiveObjects: bool = False,
            returnsNone: bool = None,
            countRepeatInstances: bool = None,
            ignoreZeroes: bool = None,
            rsid: str = None,
            resolveColumns: bool = True,
            save: bool = False,
            returnClass: bool = True,
            workspaceClass: type = None,
            workspaceKwargs: dict = None,
    ) -> Union[Workspace, dict]:
        """
        Return an instance of Workspace that contains the data requested.
        Argumnents:
            request : REQUIRED : either a dictionary of a JSON file that contains the request information.
            limit : OPTIONAL : number of results per request (default 1000)
            n_results : OPTIONAL : total number of results returns. Use "inf" to return everything (default "inf")
            allowRemoteLoad : OPTIONAL : Controls if Oberon should remote load data. Default behavior is true with fallback to false if remote data does not exist
            useCache : OPTIONAL : Use caching for faster requests (Do not do any report caching)
            useResultsCache : OPTIONAL : Use results caching for faster reporting times (This is a pass through to Oberon which manages the Cache)
            includeOberonXml : OPTIONAL : Controls if Oberon XML should be returned in the response - DEBUG ONLY
            includePredictiveObjects : OPTIONAL : Controls if platform Predictive Objects should be returned in the response. Only available when using Anomaly Detection or Forecasting- DEBUG ONLY
            returnsNone : OPTIONAL: Overwritte the request setting to return None values.
            countRepeatInstances : OPTIONAL: Overwrite the request setting to count repeatInstances values.
            ignoreZeroes : OPTIONAL : Ignore zeros in the results
            rsid : OPTIONAL : Overwrite the ReportSuiteId used for report. Only works if the same components are presents.
            resolveColumns: OPTIONAL : automatically resolve columns from ID to name for calculated metrics & segments. Default True. (works on returnClass only)
            save : OPTIONAL : If you want to save the data (in JSON or CSV, depending the class is used or not)
            returnClass : OPTIONAL : return the class building dataframe and better comprehension of data. (default yes)
        kwargs:
        * workspaceClass : OPTIONAL : class to instantiate instead of Workspace (e.g. TargetWorkspace). Must share the same __init__ signature.
        * workspaceKwargs : OPTIONAL : additional keyword arguments forwarded to workspaceClass.__init__ beyond the standard Workspace parameters.
        """
        if self.loggingEnabled:
            self.logger.debug(f"Start getReport")
        path = "/reports"
        params = {
            "allowRemoteLoad": allowRemoteLoad,
            "useCache": useCache,
            "useResultsCache": useResultsCache,
            "includeOberonXml": includeOberonXml,
            "includePlatformPredictiveObjects": includePredictiveObjects,
        }
        workspaceClass = workspaceClass if workspaceClass is not None else Workspace
        workspaceKwargs = workspaceKwargs if workspaceKwargs is not None else {}
        if type(request) == dict:
            dataRequest = request
        elif isinstance(request, RequestCreator):
            dataRequest = request.to_dict()
        elif ".json" in request:
            with open(request, "r") as f:
                dataRequest = json.load(f)
        else:
            raise ValueError("Require a JSON or Dictionary to request data")
        ### Settings
        dataRequest = deepcopy(dataRequest)
        dataRequest.setdefault("settings", {})
        dataRequest["settings"]["page"] = 0
        dataRequest["settings"]["limit"] = limit
        if returnsNone:
            dataRequest["settings"]["nonesBehavior"] = "return-nones"
        elif dataRequest['settings'].get('nonesBehavior', False) != False:
            pass  ## keeping current settings
        else:
            dataRequest["settings"]["nonesBehavior"] = "exclude-nones"
        if countRepeatInstances:
            dataRequest["settings"]["countRepeatInstances"] = True
        elif dataRequest["settings"].get("countRepeatInstances", False) != False:
            pass  ## keeping current settings
        else:
            dataRequest["settings"]["countRepeatInstances"] = False
        if rsid is not None:
            dataRequest["rsid"] = rsid
        if ignoreZeroes:
            dataRequest.setdefault("statistics", {})["ignoreZeroes"] = True
        deepCopyRequest = deepcopy(dataRequest)
        ### Request data
        if self.loggingEnabled:
            self.logger.debug(f"getReport request: {json.dumps(dataRequest, indent=4)}")
        res = self.connector.postData(
            self.endpoint_company + path, data=dataRequest, params=params
        )
        if "errorCode" in res or "error" in res:
            error_code = res.get("errorCode", res.get("error", "unknown"))
            error_msg = res.get("errorDescription", res.get("message", ""))
            raise RuntimeError(f"Analytics API returned an error: {error_code} — {error_msg}")
        if "rows" in res.keys():
            reportType = "normal"
            if self.loggingEnabled:
                self.logger.debug(f"reportType: {reportType}")
            dataRows = res.get("rows", [])
            columns = res.get("columns")
            summaryData = res.get("summaryData")
            totalElements = res.get("numberOfElements", 0)
            lastPage = res.get("lastPage", True)
            if float(len(dataRows)) >= float(n_results):
                ## force end of loop when a limit is set on n_results
                lastPage = True
            while lastPage != True:
                dataRequest["settings"]["page"] += 1
                res = self.connector.postData(
                    self.endpoint_company + path, data=dataRequest, params=params
                )
                if "errorCode" in res or "error" in res:
                    error_code = res.get("errorCode", res.get("error", "unknown"))
                    error_msg = res.get("errorDescription", res.get("message", ""))
                    raise RuntimeError(f"Analytics API returned an error on page {dataRequest['settings']['page']}: {error_code} — {error_msg}")
                page_rows = res.get("rows")
                if page_rows is None:
                    raise RuntimeError(f"Analytics API returned no rows on page {dataRequest['settings']['page']}. Full response: {res}")
                dataRows += page_rows
                lastPage = res.get("lastPage", True)
                totalElements += res.get("numberOfElements", 0)
                if float(len(dataRows)) >= float(n_results):
                    ## force end of loop when a limit is set on n_results
                    lastPage = True
            if self.loggingEnabled:
                self.logger.debug(f"loop for report over: {len(dataRows)} results")
            if returnClass == False:
                return dataRows
            ### create relation between metrics and filters applied
            columnIdRelations = {
                obj["columnId"]: obj["id"]
                for obj in dataRequest["metricContainer"]["metrics"]
            }
            filterRelations = {
                obj["columnId"]: obj["filters"]
                for obj in dataRequest["metricContainer"]["metrics"]
                if len(obj.get("filters", [])) > 0
            }
            metricFilters = {}
            metricFilterTranslation = {}
            for filter in dataRequest["metricContainer"].get("metricFilters", []):
                filterId = filter["id"]
                if filter["type"] == "breakdown":
                    filterValue = f"{filter['dimension']}:{filter['itemId']}"
                    metricFilters[filter["dimension"]] = filter["itemId"]
                elif filter["type"] == "dateRange":
                    filterValue = f"{filter['dateRange'] if 'dateRange' in filter.keys() else filter['dateRangeId']}"
                    metricFilters[filterValue] = filterValue
                elif filter["type"] == "segment":
                    filterValue = f"{filter['segmentId']}"
                    if filterValue.startswith("s") and filterValue[1].isdigit():
                        seg = self.getSegment(filterValue)
                        metricFilters[filterValue] = seg["name"]
                else:
                    filterValue = filterId  ## fallback: use the filter id itself
                metricFilterTranslation[filterId] = filterValue
            metricColumns = {}
            for colId in columnIdRelations.keys():
                metricColumns[colId] = columnIdRelations[colId]
                for element in filterRelations.get(colId, []):
                    metricColumns[colId] += f":::{metricFilterTranslation[element]}"
        else:
            if returnClass == False:
                return res
            reportType = "static"
            if self.loggingEnabled:
                self.logger.debug(f"reportType: {reportType}")
            columns = None  ## no "columns" key in response
            summaryData = res.get("summaryData")
            (
                nb_columns,
                tableColumnIds,
                segmentApplied,
                filterRelations,
                dataRows,
            ) = self._decrypteStaticData(dataRequest=dataRequest, response=res, resolveColumns=resolveColumns)
            ### Findings metrics
            metricFilters = {}
            metricColumns = []
            for i in range(nb_columns):
                metric: str = res["columns"]["columnIds"][i]
                metricName = metric.split(":::")[0]
                if metricName.startswith("cm"):
                    calcMetric = self.getCalculatedMetric(metricName)
                    metricName = calcMetric["name"]
                correspondingStatic = tableColumnIds[metric]
                ## if the static row has a filter
                if correspondingStatic in list(filterRelations.keys()):
                    ## finding segment applied to metrics
                    for element in filterRelations[correspondingStatic]:
                        segId: str = segmentApplied[element]
                        metricName += f":::{segId}"
                        metricFilters[segId] = segId
                        if segId.startswith("s") and segId[1].isdigit():
                            seg = self.getSegment(segId)
                            metricFilters[segId] = seg["name"]
                metricColumns.append(metricName)
                ### ending with ['metric1','metric2 + segId',...]
        ### preparing data points
        if self.loggingEnabled:
            self.logger.debug(f"preparing data")
        preparedData = self._prepareData(dataRows, reportType=reportType)
        if returnClass:
            if self.loggingEnabled:
                self.logger.debug(f"returning Workspace class")
            ## Using the class
            klass = workspaceClass if workspaceClass is not None else Workspace
            data = klass(
                responseData=preparedData,
                dataRequest=deepCopyRequest,
                columns=columns,
                summaryData=summaryData,
                analyticsConnector=self,
                reportType=reportType,
                metrics=metricColumns,  ## for normal type   ## for staticReport
                metricFilters=metricFilters,
                resolveColumns=resolveColumns,
                **(workspaceKwargs or {}),
            )
            if save:
                data.to_csv()
            return data


    def getTargetReport(self,
                        activity:str=None,
                        timeframe:str=None,
                        rsid:str=None,
                        metrics:list=None,
                        segments:list=None,
                        confidenceLevel:float=0.95,
                        evaluation:str='2sides',
                        controlGroup:str=None,
                        method:str='z-test',
                        **kwargs
                        )->"TargetWorkspace":
        """
        Build a report for target activities.
        It will return a TargetWorkspace instance containing the experience-level data,
        confidence/significance columns, and methods for conversion rate and uplift analysis.
        Arguments:
            activity : REQUIRED : The name of the activity you want to retrieve. If multiple activities have the same name, it will take the most recent one.
            timeframe : REQUIRED : The timeframe for which you want to retrieve the data. It should be in format "YYYY-MM-DD/YYYY-MM-DD"
            rsid : REQUIRED : The report suite ID to be used
            metrics : REQUIRED : List of metrics Ids you want to retrieve such as ["metrics/event1","cm_12321"]
                if the metric is a calculated metric, you can also use the name of the metric instead of the ID. 
                In that case, the function will look for the metric with that name and use its ID. If multiple metrics have the same name, it will take the most recent one.
            segments : OPTIONAL : If you wish to add a segments to your reporting.
                Either a list of segment Ids or list of name of segments. 
                if segment name is used, the function will look for the segment with that name and use its ID. If multiple segments have the same name, it will take the most recent one.
            confidenceLevel : OPTIONAL : confidence level threshold used to determine statistical significance (default 0.95)
            evaluation : OPTIONAL : "leftOneSided", "rightOneSided" or "2sides" (default "2sides")
            controlGroup : OPTIONAL : Name of the experience to use as the control group.
                If not provided, the experience whose name contains "default" (case-insensitive) is used.
                Note: confidence is computed when at least 2 metrics are provided.
                The first metric is used as the base exposure count (N) and each subsequent metric as a conversion count.
                e.g. metrics=["metrics/vists","My Calculated Metrics"] -> rate = Web Requests / occurrences
                e.g. metrics=["metrics/uniquevisitors","cm_1232214","other_metric"] -> rate = other_metric
            method : OPTIONAL : Statistical test used to compute confidence.
                "z-test" (default) : two-proportion Z-test with pooled variance. Reliable for large sample sizes.
                "t-test" : Welch's t-test with unpooled variance. More robust when groups have different sizes or rates.
        """
        if activity is None:
            raise ValueError("Require an activity name")
        if timeframe is None:
            raise ValueError("Require a timeframe")
        elif timeframe.count("/") != 1:
            raise ValueError("timeframe should be in format 'YYYY-MM-DDT00:00:00.000//YYYY-MM-DDT00:00:00.000'")
        if rsid is None:
            raise ValueError("Require a report suite ID")
        if metrics is None:
            raise ValueError("Require a list of metrics")
        api_call_count = 0
        global_request = RequestCreator()
        global_request.setRSID(rsid)
        if timeframe.count("/") == 1 and "T" not in timeframe:
            timeframe = timeframe.replace("/", "T00:00:00.000/") + "T00:00:00.000"
        global_request.addGlobalFilter(timeframe)
        global_request.setDimension('variables/targetraw.activity')
        all_metrics = None
        for metric in metrics:
            if metric.startswith("metrics/") or metric.startswith("cm"):
                global_request.addMetric(metric)
            else:
                if all_metrics is None:
                    all_metrics = []
                    all_metrics += self.getMetrics(rsid=rsid, format="raw")
                    all_metrics += self.getCalculatedMetrics(format="raw")
                    api_call_count += 2
                my_metric = [met['id'] for met in all_metrics if met["name"] == metric]
                if len(my_metric) == 0:
                    raise ValueError(f"metric {metric} not found")
                global_request.addMetric(my_metric[0])
        all_segments = None
        segmentIds_requests = []
        for segment in segments or []:
            if segment.startswith("s") and segment[1].isnumeric():
                segmentIds_requests.append(segment)
                global_request.addGlobalFilter(segment)
            else:
                if all_segments is None:
                    all_segments = []
                    all_segments += self.getSegments(format="raw")
                    api_call_count += 1
                my_segment = [seg['id'] for seg in all_segments if seg["name"] == segment]
                if len(my_segment) == 0:
                    raise ValueError(f"segment {segment} not found")
                segmentIds_requests.append(my_segment[0])
                global_request.addGlobalFilter(my_segment[0])
        reportActivities = self.getReport2(global_request, returnClass=True)
        api_call_count += 1
        df_activities = reportActivities.dataframe.copy()
        itemId = df_activities.loc[df_activities["variables/targetraw.activity"] == activity, "itemId"].values[0]
        ## ensuring which experiences exist for that activity
        activty_breakdown = reportActivities.breakdown(index=activity, dimension='variables/targetraw.activityexperience')
        api_call_count += 1
        df_breakdown = activty_breakdown.dataframe.copy()
        ### elements expected in the final result
        list_items = [el.split('> ').pop() for el in df_breakdown['variables/targetraw.activityexperience'].to_list()]
        report_activities = RequestCreator()
        report_activities.setRSID(rsid)
        report_activities.setDimension('variables/targetraw.experience')
        for metric in metrics:
            if metric.startswith("metrics/") or metric.startswith("cm_"):
                report_activities.addMetric(metric)
            else:
                if all_metrics is None:
                    all_metrics = []
                    all_metrics += self.getMetrics(rsid=rsid, format="raw")
                    all_metrics += self.getCalculatedMetrics(format="raw")
                    api_call_count += 2
                my_metric = [met['id'] for met in all_metrics if met["name"] == metric]
                if len(my_metric) == 0:
                    raise ValueError(f"metric {metric} not found")
                report_activities.addMetric(my_metric[0])
        report_activities.addGlobalFilter(timeframe)
        for seg in segmentIds_requests:
            report_activities.addGlobalFilter(seg)
        activity_filter = f"variables/targetraw.activity:::{itemId}"
        report_activities.addMetricFilter(metricId="all", filterId=f"variables/targetraw.activity:::{itemId}")
        api_call_count += 1
        return self.getReport2(
            report_activities,
            returnClass=True,
            workspaceClass=TargetWorkspace,
            workspaceKwargs={
                'activityName': activity,
                'list_items': list_items,
                'controlGroup': controlGroup,
                'targetMetrics': metrics,
                'confidenceLevel': confidenceLevel,
                'evaluation': evaluation,
                'method': method,
                'apiCalls': api_call_count,
                'activityFilter':activity_filter
            }
        )